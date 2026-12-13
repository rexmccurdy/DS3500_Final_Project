from pathlib import Path

import pandas as pd
import pytest

import main
from data_pipeline import create_cleaning_report, process_data
from data_pipeline.data_processor import handle_missing, remove_outliers

NO_FILTERS = {"start_month": None, "end_month": None, "categories": [], "products": []}
HEADER = b"date,product,category,units_sold,unit_price,revenue,cost\n"


def upload(client, body, name="data.csv"):
    return client.post("/upload", files={"file": (name, body, "text/csv")})


def test_health(client):
    assert client.get("/health").json() == {"status": "ok", "version": "2.0.0"}


def test_upload_and_persist(client, test_storage, uploaded_sales):
    assert uploaded_sales["rows"] == 6
    assert test_storage.count_rows() == 6


def test_month_column_is_accepted_as_date(client):
    body = b"month,product,category,units_sold,unit_price,revenue,cost\n2024-01,Latte,Coffee,1,1,1,1\n"
    response = upload(client, body)
    assert response.status_code == 200 and "date" in response.json()["column_names"]


@pytest.mark.parametrize("name, body, text", [
    ("data.txt", b"a,b", "Only CSV"),
    ("data.csv", b"date,product\n2024-01,Latte\n", "Missing required columns"),
    ("data.csv", HEADER + b"2024-13,Latte,Coffee,1,1,1,1\n", "YYYY-MM"),
    ("data.csv", HEADER, "no data"),
])
def test_bad_uploads_rejected(client, name, body, text):
    response = upload(client, body, name)
    assert response.status_code == 400
    assert text in response.json()["detail"]


def test_data_endpoint(client, uploaded_sales):
    body = client.get("/data", params={"limit": 2}).json()
    assert body["total_rows"] == 6 and len(body["data"]) == 2


def test_summary_endpoint(client, uploaded_sales):
    body = client.get("/analysis/summary").json()
    assert body["total_revenue"] == 2117.5 and body["total_profit"] == 1192.5
    filtered = client.get("/analysis/summary", params={"category": ["Coffee"]}).json()
    assert filtered["total_revenue"] == 1485.0


def test_list_and_filter_sales(client, uploaded_sales):
    rows = client.get("/sales", params={"limit": 2}).json()
    assert len(rows) == 2 and rows[0]["id"] == 1
    rows = client.get("/sales", params={"start_month": "2024-03"}).json()
    assert {r["month"] for r in rows} == {"2024-03"}


def test_analysis_endpoints(client, uploaded_sales):
    cats = client.get("/analysis/categories").json()
    assert [c["category"] for c in cats] == ["Coffee", "Bakery", "Tea"]
    monthly = client.get("/analysis/monthly", params={"window": 2}).json()
    assert [m["rolling_revenue"] for m in monthly] == [637.5, 698.75, 740.0]
    top = client.get("/analysis/top-products", params={"n": 2, "metric": "profit"}).json()
    assert top[0]["product"] == "Latte" and len(top) == 2
    assert client.get("/filters/options").json()["categories"] == ["Bakery", "Coffee", "Tea"]


def test_empty_result_is_200_empty_list(client, uploaded_sales):
    response = client.get("/analysis/categories", params={"category": ["Nope"]})
    assert response.status_code == 200 and response.json() == []


def test_reversed_range_is_400(client):
    response = client.get("/analysis/summary",
                          params={"start_month": "2024-03", "end_month": "2024-01"})
    assert response.status_code == 400


@pytest.mark.parametrize("path, params", [
    ("/analysis/summary", {"start_month": "March"}),
    ("/analysis/monthly", {"window": 0}),
    ("/analysis/top-products", {"metric": "cost"}),
    ("/analysis/top-products", {"n": 0}),
    ("/sales", {"limit": 0}),
])
def test_invalid_params_are_422(client, path, params):
    assert client.get(path, params=params).status_code == 422


def test_cache_hit_skips_database(client, uploaded_sales, monkeypatch):
    first = client.get("/analysis/summary", params={"category": "Coffee"})

    def fail(*args, **kwargs):
        pytest.fail("A cache hit should not query the database")

    monkeypatch.setattr(main.storage, "summary", fail)
    second = client.get("/analysis/summary", params={"category": "Coffee"})
    assert second.json() == first.json()


def test_cache_key_includes_parameters(client, uploaded_sales):
    one = client.get("/analysis/monthly", params={"window": 1}).json()
    assert main.cache.get("monthly", {**NO_FILTERS, "window": 1}) == one
    assert main.cache.get("monthly", {**NO_FILTERS, "window": 2}) is None
    two = client.get("/analysis/monthly", params={"window": 2}).json()
    assert one != two


def test_upload_and_process_invalidate_cache(client, uploaded_sales, sample_csv_bytes):
    client.get("/analysis/summary")
    assert main.cache.client.dbsize() > 0
    assert upload(client, sample_csv_bytes).status_code == 200
    assert main.cache.client.dbsize() == 0

    client.get("/analysis/summary")
    assert main.cache.client.dbsize() > 0
    assert client.post("/process", json={}).status_code == 200
    assert main.cache.client.dbsize() == 0


def test_process_removes_duplicates_and_fills_missing(client, test_storage):
    body = (HEADER +
            b"2024-01,Latte,Coffee,10,4.5,45,20\n"
            b"2024-01,Latte,Coffee,10,4.5,45,20\n"
            b"2024-02,Latte,Coffee,10,4.5,,20\n")
    upload(client, body)
    report = client.post("/process", json={}).json()
    assert report["cleaning_report"]["rows_removed"] == 1
    assert test_storage.count_rows() == 2
    assert client.get("/analysis/summary").json()["total_revenue"] == 45.0  # blank -> 0


def test_process_without_data_is_404(client):
    assert client.post("/process", json={}).status_code == 404


# RM - tests for 5 year dataset
FIVE_YEAR = Path("fixtures") / "monthly_product_sales_5yr.csv"


@pytest.fixture
def five_year_df():
    """Raw 5-year file: 611 rows (10 exact duplicates); `type`/`rev` stand in for category/revenue."""
    return pd.read_csv(FIVE_YEAR)


@pytest.fixture
def five_year_csv(five_year_df):
    """The same data after the column mapping Streamlit applies (type->category, rev->revenue)."""
    mapped = five_year_df.rename(columns={"type": "category", "rev": "revenue"})
    return mapped.to_csv(index=False).encode()


def test_process_5yr_removes_duplicates(client, test_storage, five_year_csv):
    assert upload(client, five_year_csv).json()["rows"] == 611
    response = client.post("/process", json={})
    assert response.status_code == 200
    report = response.json()
    assert report["validation_rows_removed"] == 0
    assert report["cleaning_report"]["rows_removed"] == 10
    assert test_storage.count_rows() == 601


def test_cleaning_report_5yr(five_year_df):
    config = {"processing": {"remove_duplicates": True}}
    cleaned = process_data(five_year_df, config)
    report = create_cleaning_report(five_year_df, cleaned)
    assert report["rows_before"] == 611
    assert report["rows_after"] == 601
    assert report["rows_removed"] == 10
    assert report["columns_before"] == 7
    assert report["columns_after"] == 8  # process_data adds an id column
    assert report["columns_removed"] == 0  # adding the id column removes nothing


# ---------------------------------------------------------------- /process endpoint
def test_process_drop_missing_rows(client, test_storage):
    body = (HEADER +
            b"2024-01,Latte,Coffee,10,4.5,45,20\n"
            b"2024-02,Latte,Coffee,10,4.5,,20\n")
    upload(client, body)
    config = {"processing": {"missing": {"enabled": True, "method": "drop"}}}
    response = client.post("/process", json=config)
    assert response.status_code == 200
    assert test_storage.count_rows() == 1


def test_process_reports_invalid_numeric_rows(client, test_storage):
    rows = b"".join(b"2024-01,Latte,Coffee,%d,4.5,45,20\n" % i for i in range(1, 10))
    upload(client, HEADER + rows + b"2024-01,Latte,Coffee,abc,4.5,45,20\n")
    report = client.post("/process", json={}).json()
    assert report["validation_rows_removed"] == 1
    assert test_storage.count_rows() == 9


def test_process_removes_outliers(client, test_storage):
    # units_sold differs per row so none are removed as duplicates
    rows = b"".join(b"2024-01,Latte,Coffee,%d,1,%d,1\n" % (i, 100 + i % 3) for i in range(20))
    upload(client, HEADER + rows + b"2024-01,Latte,Coffee,99,1,100000,1\n")
    config = {"processing": {"outliers": {
        "enabled": True, "columns": ["revenue"], "method": "iqr", "threshold": 1.5}}}
    report = client.post("/process", json=config).json()
    assert report["cleaning_report"]["rows_removed"] == 1
    assert test_storage.count_rows() == 20


def test_process_bad_outlier_method_is_400(client, uploaded_sales):
    config = {"processing": {"outliers": {
        "enabled": True, "columns": ["revenue"], "method": "bogus", "threshold": 1.5}}}
    response = client.post("/process", json=config)
    assert response.status_code == 400
    assert "bogus" in response.json()["detail"]


def test_process_bad_missing_method_is_400(client, uploaded_sales):
    config = {"processing": {"missing": {"enabled": True, "method": "bogus"}}}
    assert client.post("/process", json=config).status_code == 400


# RM - cleaning ValueErrors
def test_handle_missing_unsupported_method_raises():
    with pytest.raises(ValueError, match="unsupported"):
        handle_missing(pd.DataFrame({"a": [1, None]}), "bogus")


def test_remove_outliers_unsupported_method_raises():
    with pytest.raises(ValueError, match="not accepted"):
        remove_outliers(pd.DataFrame({"a": [1, 2, 3]}), ["a"], "bogus", 1.5)


def test_process_data_propagates_value_error():
    config = {"processing": {"outliers": {
        "enabled": True, "columns": ["a"], "method": "bogus", "threshold": 1.5}}}
    with pytest.raises(ValueError):
        process_data(pd.DataFrame({"a": [1, 2, 3]}), config)


# RM - outlier methods
@pytest.fixture
def outlier_df():
    """30 tightly clustered values (10-12) plus a single extreme value."""
    return pd.DataFrame({"value": [10 + i % 3 for i in range(30)] + [1000]})


@pytest.mark.parametrize("method, threshold", [("iqr", 1.5), ("zscore", 3)])
def test_remove_outliers_drops_extreme_value(outlier_df, method, threshold):
    cleaned = remove_outliers(outlier_df, ["value"], method, threshold)
    assert 1000 not in cleaned["value"].values
    assert len(cleaned) == 30  # every normal row is kept


@pytest.mark.parametrize("method, threshold", [("iqr", 1.5), ("zscore", 3)])
def test_remove_outliers_keeps_clean_data(method, threshold):
    df = pd.DataFrame({"value": [10 + i % 3 for i in range(30)]})
    assert len(remove_outliers(df, ["value"], method, threshold)) == 30


def test_remove_outliers_skips_missing_and_text_columns(outlier_df):
    outlier_df["label"] = "x"
    cleaned = remove_outliers(outlier_df, ["nope", "label"], "iqr", 1.5)
    assert len(cleaned) == len(outlier_df)
