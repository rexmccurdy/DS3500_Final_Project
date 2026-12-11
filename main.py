import io
import json
import logging
import sqlite3
from pathlib import Path
from typing import Literal

import pandas as pd
from fastapi import Depends, FastAPI, File, HTTPException, Query, UploadFile

from data_pipeline import create_cleaning_report, process_data, validate_dataframe
from src import (
    CategoryRow,
    DataCache,
    DataResponse,
    DATE_PATTERN,
    FilterOptions,
    HealthResponse,
    MonthlyRow,
    ProcessConfig,
    ProcessingReport,
    ProductRow,
    REQUIRED_COLUMNS,
    SalesRow,
    Storage,
    SummaryResponse,
    UploadInfo,
    log_requests,
    setup_logging,
)

setup_logging(verbose=True)
logger = logging.getLogger(__name__)

app = FastAPI(title="Business Sales Analytics API", version="2.0.0")
app.middleware("http")(log_requests)
storage = Storage()
cache = DataCache()


# ---------------------------------------------------------------- helpers
def get_filters(
    start_month: str | None = Query(default=None, pattern=DATE_PATTERN, description="YYYY-MM, inclusive"),
    end_month: str | None = Query(default=None, pattern=DATE_PATTERN, description="YYYY-MM, inclusive"),
    category: list[str] = Query(default=[]),
    product: list[str] = Query(default=[]),
):
    """Optional filters shared by every analysis endpoint."""
    if start_month and end_month and start_month > end_month:
        logger.warning(f"Reversed month range: {start_month} > {end_month}")
        raise HTTPException(status_code=400, detail="start_month must not be after end_month")
    return {
        "start_month": start_month,
        "end_month": end_month,
        "categories": category,
        "products": product,
    }


def cached_response(endpoint, params, compute):
    """Return the cached response for (endpoint, params), or compute and cache it."""
    hit = cache.get(endpoint, params)
    if hit is not None:  # [] is a valid cached result
        return hit
    result = compute()
    cache.set(endpoint, params, result)
    return result


def check_sales_columns(df):
    """Accept `month` as an alias for `date`; require the columns analysis needs."""
    if "date" not in df.columns and "month" in df.columns:
        df = df.rename(columns={"month": "date"})
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise HTTPException(status_code=400, detail=f"Missing required columns: {', '.join(missing)}")
    if not df["date"].astype(str).str.match(DATE_PATTERN).all():
        raise HTTPException(status_code=400, detail="date must use YYYY-MM format for every row")
    return df


# ---------------------------------------------------------------- endpoints
@app.get("/health", response_model=HealthResponse)
def health_check():
    return HealthResponse(status="ok", version=app.version)


@app.post("/upload", response_model=UploadInfo)
async def upload_data(
    file: UploadFile = File(...),
    strict: bool = Query(default=True, description="Reject files missing the required sales columns"),
):
    """Replace stored sales data with an uploaded CSV."""
    if Path(file.filename or "").suffix.lower() != ".csv":
        raise HTTPException(status_code=400, detail="Only CSV files are supported")

    try:
        content = await file.read()
        df = pd.read_csv(io.BytesIO(content))
    except (pd.errors.EmptyDataError, pd.errors.ParserError, UnicodeDecodeError):
        logger.warning(f"Failed to read CSV file: {file.filename}")
        raise HTTPException(status_code=400, detail="Invalid CSV file")

    if df.empty:
        raise HTTPException(status_code=400, detail="CSV contains no data")
    if strict:
        df = check_sales_columns(df)

    try:
        storage.save(df)
    except sqlite3.Error:
        raise HTTPException(status_code=500, detail="Could not save data")
    cache.invalidate()

    logger.info(f"Saved {len(df)} rows from {file.filename}")
    return UploadInfo(
        filename=file.filename,
        rows=len(df),
        columns=len(df.columns),
        column_names=df.columns.tolist(),
    )


@app.get("/data", response_model=DataResponse)
def get_dataset(limit: int = Query(default=100_000, ge=1)):
    """All stored rows (up to `limit`) with total row count."""
    params = {"limit": limit}

    def compute():
        df = storage.get()
        if "id" not in df.columns:
            df.insert(0, "id", range(1, len(df) + 1))
        records = json.loads(df.head(limit).to_json(orient="records"))
        return {"data": records, "total_rows": len(df)}

    response = cached_response("data", params, compute)
    logger.info(f"Returned {len(response['data'])} of {response['total_rows']} rows")
    return response


@app.get("/filters/options", response_model=FilterOptions)
def get_filter_options():
    """Categories, products and month range available for filter widgets."""
    return cached_response("filters_options", {}, storage.filter_options)


@app.get("/sales", response_model=list[SalesRow])
def get_sales(
    filters: dict = Depends(get_filters),
    limit: int = Query(default=100, ge=1, le=1000),
):
    """Stored rows matching the filters, oldest month first."""
    params = {**filters, "limit": limit}
    rows = cached_response("sales", params, lambda: storage.query_sales(limit=limit, **filters))
    logger.info(f"Returned {len(rows)} sales rows")
    return rows


@app.get("/analysis/summary", response_model=SummaryResponse)
def get_summary(filters: dict = Depends(get_filters)):
    """Total revenue, cost, profit, margin and units for the filters."""
    result = cached_response("summary", filters, lambda: storage.summary(**filters))
    logger.info(f"Returned summary over {result['records']} records")
    return result


@app.get("/analysis/categories", response_model=list[CategoryRow])
def get_categories(filters: dict = Depends(get_filters)):
    """Revenue, cost and profit per category (highest revenue first)."""
    result = cached_response("categories", filters, lambda: storage.by_category(**filters))
    logger.info(f"Returned category summary: groups={len(result)}")
    return result


@app.get("/analysis/monthly", response_model=list[MonthlyRow])
def get_monthly(
    filters: dict = Depends(get_filters),
    window: int = Query(default=3, ge=1, le=60, description="Rolling window in months"),
):
    """Monthly revenue/profit with rolling averages."""
    params = {**filters, "window": window}
    result = cached_response("monthly", params, lambda: storage.monthly(window=window, **filters))
    logger.info(f"Returned monthly trend: months={len(result)}, window={window}")
    return result


@app.get("/analysis/top-products", response_model=list[ProductRow])
def get_top_products(
    filters: dict = Depends(get_filters),
    n: int = Query(default=5, ge=1, le=50),
    metric: Literal["revenue", "profit", "units_sold"] = "revenue",
):
    """Top n products ranked by revenue, profit or units sold."""
    params = {**filters, "n": n, "metric": metric}
    result = cached_response(
        "top_products", params, lambda: storage.top_products(n=n, metric=metric, **filters)
    )
    logger.info(f"Returned top products: n={len(result)}, metric={metric}")
    return result


@app.post("/process", response_model=ProcessingReport)
def process_dataset(config: ProcessConfig):
    """Clean the stored data with the data pipeline and save the result."""
    df = storage.get()
    if df.empty:
        raise HTTPException(status_code=404, detail="Dataset not found.")

    config_dict = config.model_dump()

    try:
        pre_validation = df.copy()
        df, numeric_columns = validate_dataframe(df)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    post_validation = df.copy()
    try:
        df = process_data(df, config_dict)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    cleaning_report = create_cleaning_report(post_validation, df)

    try:
        storage.save(df)
    except sqlite3.Error:
        raise HTTPException(status_code=500, detail="Could not save processed data")
    cache.invalidate()

    logger.info(f"Dataset processed, "
                f"{len(post_validation) - len(df)} rows removed, "
                f"Cleaning report: {cleaning_report}")
    return ProcessingReport(
        validation_rows_removed=len(pre_validation) - len(post_validation),
        cleaning_report=cleaning_report,
    )
