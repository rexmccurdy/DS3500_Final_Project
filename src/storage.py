import logging
import sqlite3

import pandas as pd

from .database import get_connection, initialize_database

logger = logging.getLogger(__name__)

# Columns the analysis endpoints need. The CSV may contain more.
REQUIRED_COLUMNS = ["date", "product", "category", "units_sold", "unit_price", "revenue", "cost"]
DATE_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])$"  # YYYY-MM

# Whitelist: user-supplied metric names are mapped to SQL here, never interpolated.
METRIC_SQL = {
    "revenue": "SUM(revenue)",
    "profit": "SUM(revenue) - SUM(cost)",
    "units_sold": "SUM(units_sold)",
}


def build_where(start_month=None, end_month=None, categories=None, products=None):
    """Return (WHERE clause, parameters) for the optional filters."""
    clauses, params = [], []
    if start_month:
        clauses.append("date >= ?")
        params.append(start_month)
    if end_month:
        clauses.append("date <= ?")
        params.append(end_month)
    if categories:
        clauses.append(f"category IN ({', '.join('?' * len(categories))})")
        params.extend(categories)
    if products:
        clauses.append(f"product IN ({', '.join('?' * len(products))})")
        params.extend(products)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return where, params


class Storage:
    def __init__(self, db_path="data/finances.db"):
        self.db_path = db_path
        initialize_database(self.db_path)

    def save(self, df):
        """Replace all stored rows with df. Raises sqlite3.Error on failure."""
        connection = get_connection(self.db_path)
        try:
            df = df.astype(object).where(df.notna(), None)
            connection.execute("DELETE FROM finances")
            df.to_sql("finances", connection, if_exists="replace", index=False)
            connection.commit()
            logger.debug(f"Saved {len(df)} rows of finance records")
        except sqlite3.Error:
            connection.rollback()
            logger.error("Save failed", exc_info=True)
            raise
        finally:
            connection.close()


    def get(self):
        """Return finance records as a DataFrame, ordered by id."""
        connection = get_connection(self.db_path)
        try:
            return pd.read_sql_query("SELECT * FROM finances", connection)
        finally:
            connection.close()


    def select_columns(self, columns, limit=5):
        """Return id plus the requested movie columns, ordered by id."""
        if not columns:
            logger.error("Select at least one column")
            raise ValueError("Select at least one column")

        connection = get_connection(self.db_path)
        cursor = connection.execute("SELECT * FROM finances LIMIT 0")
        true_cols = [desc[0] for desc in cursor.description]

        for column in columns:
            if column not in true_cols:
                logger.error(f"Unsupported column: {column}")
                raise ValueError(f"Unsupported column: {column}")

        selected_columns = ", ".join(["id"] + columns)
        try:
            sql_statement = f"SELECT {selected_columns} FROM finances ORDER BY id"
            rows = connection.execute(sql_statement).fetchall()
            rows = rows[:limit]
            logger.debug(f"Selected {len(rows)} rows from columns: {selected_columns}")
            return list(dict(row) for row in rows)

        finally:
            connection.close()

    def count_rows(self):
        """Return the number of stored rows using SQL COUNT(*)."""
        try:
            connection = get_connection(self.db_path)
            sql_statement = "SELECT COUNT(*) FROM finances"
            count = connection.execute(sql_statement).fetchone()[0]
            return count
        finally:
            connection.close()

    # ------------------------------------------------------------ analysis
    def _query(self, sql, params=()):
        connection = get_connection(self.db_path)
        try:
            return [dict(r) for r in connection.execute(sql, params).fetchall()]
        finally:
            connection.close()

    def filter_options(self):
        """Distinct categories, products and the date range, for filter widgets."""
        categories = self._query("SELECT DISTINCT category FROM finances ORDER BY category")
        products = self._query(
            "SELECT DISTINCT product FROM finances ORDER BY product"
        )
        bounds = self._query("SELECT MIN(date) AS lo, MAX(date) AS hi FROM finances")[0]
        return {
            "categories": [r["category"] for r in categories],
            "products": [r["product"] for r in products],
            "min_month": bounds["lo"],
            "max_month": bounds["hi"],
        }

    def query_sales(self, limit=100, **filters):
        """Raw rows matching the filters, oldest month first."""
        where, params = build_where(**filters)
        rows = self._query(
            "SELECT rowid AS id, date AS month, product, category, units_sold, "
            f"unit_price, revenue, cost FROM finances {where} "
            "ORDER BY date, rowid LIMIT ?",
            params + [limit],
        )
        logger.debug(f"query_sales returned {len(rows)} rows")
        return rows

    def summary(self, **filters):
        """Overall KPIs for the filtered rows."""
        where, params = build_where(**filters)
        row = self._query(
            "SELECT COUNT(*) AS records, "
            "COALESCE(SUM(revenue), 0) AS total_revenue, "
            "COALESCE(SUM(cost), 0) AS total_cost, "
            "COALESCE(SUM(units_sold), 0) AS total_units "
            f"FROM finances {where}",
            params,
        )[0]
        revenue, cost = row["total_revenue"], row["total_cost"]
        profit = revenue - cost
        return {
            "records": row["records"],
            "total_revenue": round(revenue, 2),
            "total_cost": round(cost, 2),
            "total_profit": round(profit, 2),
            "profit_margin_pct": round(profit / revenue * 100, 2) if revenue else 0.0,
            "total_units": int(row["total_units"]),
        }

    def by_category(self, **filters):
        """Revenue, cost, profit and units per category, highest revenue first."""
        where, params = build_where(**filters)
        rows = self._query(
            "SELECT category, ROUND(SUM(revenue), 2) AS revenue, "
            "ROUND(SUM(cost), 2) AS cost, "
            "ROUND(SUM(revenue) - SUM(cost), 2) AS profit, "
            "SUM(units_sold) AS units_sold "
            f"FROM finances {where} GROUP BY category "
            "ORDER BY revenue DESC, category ASC",
            params,
        )
        logger.debug(f"by_category returned {len(rows)} groups")
        return rows

    def monthly(self, window=3, **filters):
        """Monthly totals plus rolling averages over `window` months."""
        where, params = build_where(**filters)
        rows = self._query(
            "SELECT date AS month, SUM(revenue) AS revenue, SUM(cost) AS cost, "
            "SUM(revenue) - SUM(cost) AS profit, SUM(units_sold) AS units_sold "
            f"FROM finances {where} GROUP BY date ORDER BY date",
            params,
        )
        if not rows:
            return []
        df = pd.DataFrame(rows)
        df["rolling_revenue"] = df["revenue"].rolling(window, min_periods=1).mean()
        df["rolling_profit"] = df["profit"].rolling(window, min_periods=1).mean()
        money = ["revenue", "cost", "profit", "rolling_revenue", "rolling_profit"]
        df[money] = df[money].round(2)
        df["units_sold"] = df["units_sold"].astype(int)
        logger.debug(f"monthly returned {len(df)} months, window={window}")
        return df.to_dict(orient="records")

    def top_products(self, n=5, metric="revenue", **filters):
        """Top n products ranked by a whitelisted metric."""
        if metric not in METRIC_SQL:
            raise ValueError(f"Unsupported metric: {metric}")
        where, params = build_where(**filters)
        rows = self._query(
            f"SELECT product, category, ROUND({METRIC_SQL[metric]}, 2) AS value "
            f"FROM finances {where} GROUP BY product, category "
            "ORDER BY value DESC, product ASC LIMIT ?",
            params + [n],
        )
        logger.debug(f"top_products returned {len(rows)} rows (metric={metric})")
        return rows
