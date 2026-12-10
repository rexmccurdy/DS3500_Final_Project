import io
import json
import logging
from pathlib import Path
import pandas as pd
from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from src import (
    Storage,
    HealthResponse,
    ProcessConfig,
    MovieUploadInfo,
    MovieProcessingReport,
    MovieCache,
    setup_logging,
    log_requests
)
from data_pipeline import create_cleaning_report, process_data, validate_dataframe


setup_logging(verbose=True)
logger = logging.getLogger(__name__)

app = FastAPI(title="Data Processing API", version="1.0.0")
app.middleware("http")(log_requests)
storage = Storage()
cache = MovieCache()

@app.get("/health", response_model=HealthResponse)
def health_check():
    return HealthResponse(status="ok", version="1.0.0")


@app.post("/upload", response_model=MovieUploadInfo)
async def upload_movies(file: UploadFile = File(...)):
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

    storage.save(df)
    cache.invalidate()

    logger.info(f"Saved {len(df)} rows from {file.filename}")

    return MovieUploadInfo(
        filename=file.filename,
        rows=len(df),
        columns=len(df.columns),
        column_names=df.columns.tolist()
    )

    

@app.get("/data")
def get_dataset(limit: int = Query(default=100_000, ge=1)):

    cached = cache.get(limit)
    if cached is not None:
        logger.info(f"Cache HIT, limit: {limit}")
        return cached
    df = storage.get()
    if "id" not in df.columns:
        df.insert(0, "id", range(1, len(df) + 1))

    records = json.loads(df.head(limit).to_json(orient="records"))
    response = {"data": records, "total_rows": len(df)}
    cache.set(limit, response)
    logger.info(f"Got {len(df)} rows from storage")
    return response



@app.get("/movies/search", response_model=list[dict])
def query_movies(
    columns: list[str] = Query(default=["title"]),
    min_rating: float = Query(default=0, ge=0, le=10),
    limit: int = Query(default=100, ge=1)
):
    try:
        movies = storage.query_movies(columns, min_rating, limit)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    logger.info(f"Returned {len(movies)} rows for selected columns: {columns}")
    return movies


@app.post(
    "/process",
    response_model=MovieProcessingReport
)
def process_dataset(config: ProcessConfig):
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

    storage.save(df)
    cache.invalidate()

    logger.info(f"Dataset processed, "
                f"{len(post_validation) - len(df)} rows removed, "
                f"Cleaning report: {cleaning_report}")
    return MovieProcessingReport(
        validation_rows_removed=len(pre_validation) - len(post_validation),
        cleaning_report=cleaning_report
    )
