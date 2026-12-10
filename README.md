# Business Sales Analytics

Lets a business owner upload monthly product sales (revenue, cost, units), clean them with the data pipeline, and explore them in a Streamlit dashboard backed by a FastAPI server, SQLite storage and a response cache.

## Run

```bash
python -m pip install -r requirements.txt
python -m uvicorn main:app --reload        # API -> http://127.0.0.1:8000/docs
python -m streamlit run streamlit_app.py   # UI  -> http://localhost:8501
python -m pytest -v                        # tests, from the repo root
```

Sample data: `fixtures/monthly_product_sales_5yr.csv`. Required columns: `date` (YYYY-MM; `month` is accepted as an alias), `product`, `category`, `units_sold`, `unit_price`, `revenue`, `cost`.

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

## Caching

GET responses are cached (fakeredis, 90 s TTL). The key contains the endpoint and every parameter that affects the result (filters, `limit`, `window`, `n`, `metric`); list filters are sorted so equivalent requests share a key. `POST /upload` and `POST /process` change the data, so they clear the whole cache; otherwise entries expire after the TTL.

## Features by team member

| Member | Feature | Tests |
| --- | --- | --- |
| Rex | Data pipeline: validation, cleaning, `/process` | _fill in_ |
| Bidisha | Filtered analysis API endpoints and parameterized cache (`main.py`, `src/storage.py`, `src/cache.py`) | `tests/test_api.py`, `tests/test_storage.py` |
| Dayeon | Streamlit dashboard | _fill in_ |
