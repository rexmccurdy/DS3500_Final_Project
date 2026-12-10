"""Storage-layer tests (no web server needed)."""
from pathlib import Path

import pandas as pd
import pytest

from src import Storage


@pytest.fixture
def storage(tmp_path):
    s = Storage(tmp_path / "finances.db")
    s.save(pd.read_csv(Path("fixtures") / "sample_sales.csv"))
    return s


def test_data_persists(storage):
    reopened = Storage(storage.db_path)
    assert reopened.count_rows() == 6
    assert reopened.get()["product"].iloc[0] == "Latte"


def test_empty_database_queries_work(tmp_path):
    s = Storage(tmp_path / "empty.db")
    assert s.summary()["profit_margin_pct"] == 0.0
    assert s.by_category() == [] and s.monthly() == []
    assert s.filter_options()["categories"] == []


def test_summary(storage):
    s = storage.summary()
    assert s["total_revenue"] == 2117.5
    assert s["total_profit"] == 1192.5
    assert s["profit_margin_pct"] == 56.32
    assert s["total_units"] == 480


def test_filters_combine(storage):
    assert storage.summary(categories=["Coffee"])["total_revenue"] == 1485.0
    assert storage.summary(start_month="2024-02", end_month="2024-02")["records"] == 2
    assert storage.summary(categories=["Tea"], products=["Latte"])["records"] == 0


def test_by_category_sorted(storage):
    rows = storage.by_category()
    assert [r["category"] for r in rows] == ["Coffee", "Bakery", "Tea"]
    assert rows[0]["profit"] == 825.0


def test_monthly_rolling(storage):
    rows = storage.monthly(window=2)
    assert [r["month"] for r in rows] == ["2024-01", "2024-02", "2024-03"]
    assert [r["rolling_revenue"] for r in rows] == [637.5, 698.75, 740.0]


def test_top_products_metrics(storage):
    assert storage.top_products(n=1)[0] == {"product": "Latte", "category": "Coffee", "value": 1485.0}
    assert storage.top_products(n=3, metric="units_sold")[0]["value"] == 330
    with pytest.raises(ValueError):
        storage.top_products(metric="cost; DROP TABLE finances")


def test_query_sales_ids_without_id_column(storage):
    rows = storage.query_sales(limit=2)
    assert [r["id"] for r in rows] == [1, 2] and rows[0]["month"] == "2024-01"


def test_filter_options(storage):
    o = storage.filter_options()
    assert o["categories"] == ["Bakery", "Coffee", "Tea"]
    assert (o["min_month"], o["max_month"]) == ("2024-01", "2024-03")
