import logging
import pandas as pd

logger = logging.getLogger(__name__)

def remove_duplicates(df):
    length = len(df)
    df = df.drop_duplicates()
    logger.debug(f"Removed {length - len(df)} duplicate rows")
    return df


def handle_missing(df, replacement="zero"):
    """Drop rows or columns containing missing values."""
    
    if replacement == "zero":
        length = len(df)
        df = df.fillna(0)
        length_after = len(df)
    elif replacement == "drop":
        length = len(df.columns)
        df = df.dropna()
        length_after = len(df.columns)
    else:
        raise ValueError(f"Replacement method unsupported: {replacement}")
    logger.debug(f"Updated {length - length_after} rows with missing values using {replacement} method")
    return df


def remove_outliers(df, columns, method, threshold):
    """Remove outliers from the specified numeric columns."""
    if method not in ["iqr", "zscore"]:
        logger.error(f"Unsupported outlier method: {method}")
        raise ValueError(f"Method not accepted: {method}")

    start_rows = len(df)
    for col in columns:
        if col not in df:
            logger.warning(f"{col} does not exist in this dataframe")
            continue

        if not pd.api.types.is_numeric_dtype(df[col]):
            logger.warning(f"{col} is not numeric, so outliers cannot be computed")
            continue

        if method == "iqr":
            q1 = df[col].quantile(0.25)
            q3 = df[col].quantile(0.75)
            iqr = q3-q1
            lower = q1 - threshold * iqr
            upper = q3 + threshold * iqr
            df = df[(df[col] >= lower) & (df[col] <= upper)]

        if method == "zscore":
            mean = df[col].mean()
            std = df[col].std()
            z_score = (df[col] - mean) / std
            df = df[z_score.abs() <= threshold]

    logger.debug(f"{start_rows - len(df)} rows removed using {method} method with a threshold of {threshold}")

    return df
        

def process_data(df, config):
    """Apply the processing steps enabled in the configuration."""
    processing = config.get("processing", {})


    if processing.get("remove_duplicates"):
        df = remove_duplicates(df)

    if processing.get("missing", {}).get("enabled"):
        method = processing.get("missing", {}).get("method")
        df = handle_missing(df, method)


    if processing.get("outliers", {}).get("enabled"):
    
        cols = processing.get("outliers", {}).get("columns")
        method = processing.get("outliers", {}).get("method")
        threshold = processing.get("outliers", {}).get("threshold")

        df = remove_outliers(df, cols, method, threshold)

    
    df = df.reset_index(drop=True)
    if "id" not in df.columns:
        df.insert(0, "id", range(1, len(df) + 1))

    return df


def create_cleaning_report(df_before, df_after):
    """Return a dictionary summarizing the cleaning results."""

    report = {}
    report["rows_before"] = len(df_before)
    report["rows_after"] = len(df_after)
    report["rows_removed"] = len(df_before) - len(df_after)

    report["columns_before"] = len(df_before.columns)
    report["columns_after"] = len(df_after.columns)
    report["columns_removed"] = len(set(df_before.columns) - set(df_after.columns))

    return report