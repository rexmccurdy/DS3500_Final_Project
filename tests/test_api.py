import pytest

import main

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
