# Business Sales Analytics

Lets a business owner upload monthly product sales (revenue, cost, units), clean them with the data pipeline, and explore them in a Streamlit dashboard backed by a FastAPI server, SQLite storage and a response cache.

## Run

```bash
python -m pip install -r requirements.txt
python -m uvicorn main:app --reload        # API -> http://127.0.0.1:8000/docs
python -m streamlit run streamlit_app.py   # UI  -> http://localhost:8501
python -m pytest -v                        # tests, from the repo root
```

Required columns: `date` (YYYY-MM; `month` is accepted as an alias), `product`, `category`, `units_sold`, `unit_price`, `revenue`, `cost`.

Sample data: `fixtures/sample_sales.csv` has the required columns. `fixtures/monthly_product_sales_5yr.csv` is a larger set with deliberately mismatched names and 10 duplicate rows: its `type` column is the `category` and its `rev` column is `revenue`. Match them on the dashboard's "Match Your Columns" step (or rename them before calling `POST /upload`, which rejects files missing required columns).

## API

| Endpoint | Description |
| --- | --- |
| `GET /health` | Status check |
| `POST /upload` | Validate columns and replace stored data from a CSV (clears cache) |
| `POST /process` | Clean stored data with the data pipeline and save it (clears cache) |
| `GET /data` | All stored rows (`limit`) with `total_rows` |
| `GET /filters/options` | Categories, products, month range |
| `GET /sales` | Rows matching filters (`limit`) |
| `GET /analysis/summary` | Revenue, cost, profit, margin, units |
| `GET /analysis/categories` | Revenue/cost/profit per category |
| `GET /analysis/monthly?window=3` | Monthly trend with rolling averages |
| `GET /analysis/top-products?n=5&metric=revenue` | Top products by `revenue`, `profit` or `units_sold` |

Shared optional filters on `/sales` and `/analysis/*`: `start_month`, `end_month` (inclusive, YYYY-MM), repeatable `category` and `product`. Reversed range -> 400; malformed parameters -> 422; no matches -> 200 with an empty result.

## Data pipeline

`POST /process` runs the stored data through two stages, then saves the result and clears the cache.

1. **Validation:** a column is numeric when at least 90% of its values parse as numbers. Rows with a non-numeric value in such a column are dropped (counted as `validation_rows_removed`).
2. **Cleaning:** duplicate removal, missing-value handling and outlier removal, each set in the request body. An `id` column is added if there is none.

Request body (every field optional; `{}` removes duplicates and fills missing values with 0):

| Field | Values |
| --- | --- |
| `processing.remove_duplicates` | `true` (default) or `false` |
| `processing.missing.method` | `zero` (fill with 0, default) or `drop` (drop rows) |
| `processing.outliers.enabled` | `false` (default) or `true` |
| `processing.outliers.columns` | numeric columns to check |
| `processing.outliers.method` | `iqr` (default) or `zscore` |
| `processing.outliers.threshold` | `1.5` by default; about `3` for `zscore` |

The response holds `validation_rows_removed` and a `cleaning_report` with rows and columns before and after, and how many were removed. No stored data -> 404; unsupported method -> 400.

## Caching

GET responses are cached (fakeredis, 90 s TTL). The key contains the endpoint and every parameter that affects the result (filters, `limit`, `window`, `n`, `metric`); list filters are sorted so equivalent requests share a key. `POST /upload` and `POST /process` change the data, so they clear the whole cache; otherwise entries expire after the TTL.

## Features by team member

| Member | Feature | Tests |
| --- | --- | --- |
| Rex | Data pipeline: validation, cleaning, `/process` endpoint, streamlit data entry and processing options | labelled in `tests/test_api.py` as RM in comments. Tests apply to 5 year data set, cleaning report and validation, and `/process` endpoint|
| Bidisha | Filtered analysis API endpoints and parameterized cache (`main.py`, `src/storage.py`, `src/cache.py`) | `tests/test_api.py`, `tests/test_storage.py` |
| Dayeon | Streamlit dashboard: CSV upload, API integration, interactive filters, metrics, and Plotly visualizations | Manual testing of dashboard functionality and API integration |