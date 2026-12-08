# TODO: Update to a general storage and instead of hard coded columns make then csv based
# TODO: Change the actual functions of the class to fit with our project

import logging
import sqlite3

import pandas as pd
from streamlit import connection

from .database import get_connection, initialize_database

logger = logging.getLogger(__name__)


class Storage:
    def __init__(self, db_path="data/finances.db"):
        self.db_path = db_path
        initialize_database(self.db_path)

    def save(self, df):
        """Replace all data rows in one transaction."""
        connection = get_connection(self.db_path)
        try:
            df = df.astype(object).where(df.notna(), None)
            sql_statement = "DELETE FROM finances"
            connection.execute(sql_statement)

            df.to_sql("finances", connection, if_exists="replace", index=False)
            connection.commit()

        except sqlite3.Error:
            logger.info("Save Failed", exc_info=True)
            connection.rollback()
        finally:
            connection.close()
            logger.debug(f"Saved {len(df)} rows of finance records")


    def get(self):
        """Return finance records as a DataFrame, ordered by id."""
        connection = get_connection(self.db_path)
        try:
            sql_statement = "SELECT * FROM finances ORDER BY id"
            rows = connection.execute(sql_statement).fetchall()
            return pd.DataFrame(rows, columns=[description[0] for description in connection.description])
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


    # commented out because no min rating, could be repurposed
    # def query_rows(self, columns, min_rating, limit):
    #     """Return selected fields from matching movies using SQL."""
    #     if not columns:
    #         logger.error("Select at least one column")
    #         raise ValueError("Select at least one column")

    #     connection = get_connection(self.db_path)
    #     cursor = connection.execute("SELECT * FROM finances LIMIT 0")
    #     true_cols = [desc[0] for desc in cursor.description]

    #     for column in columns:
    #         if column not in true_cols:
    #             logger.error(f"Unsupported column: {column}")
    #             raise ValueError(f"Unsupported column: {column}")

    #     selected_columns = ", ".join(["id"] + columns)
    #     try:
    #         sql_statement = f"SELECT {selected_columns} FROM finances WHERE rating >= {min_rating} ORDER BY rating DESC, id ASC LIMIT {limit}"
    #         rows = connection.execute(sql_statement).fetchall()
    #         logger.debug(f"Returned {len(rows)} rows from selected columns: {selected_columns}")
    #         return list(dict(row) for row in rows)
    #     finally:
    #         connection.close()

