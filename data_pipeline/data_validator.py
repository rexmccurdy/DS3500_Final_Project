import logging
import pandas as pd


logger = logging.getLogger(__name__)


def validate_dataframe(df):
    """Validate the DataFrame and return valid data.

    outputs:
    df: dataframe containing valid data
    numeric_columns: a list of column names whose values are numeric.
    """
    # If 90% of rows have a numeric value, column is labeled as numeric and text is converted to NaN
    threshold = 0.9

    original_rows = len(df)

    for col in df.columns:

        numeric_columns = []
        not_na = df[col].dropna()

        if pd.to_numeric(not_na, errors="coerce").notna().mean() < threshold:
            continue

        numeric_columns.append(col)

        invalid_rows = []
        for i, value in df[col].items():
            if pd.notna(value):
                try:
                    float(value)
                except ValueError:
                    logger.warning(f"Invalid value found in column '{col}' at row {i}: {value}")
                    invalid_rows.append(i)

        df = df.drop(invalid_rows)
 
        df[col] = pd.to_numeric(df[col])

    logger.info(f"Numeric columns identified: {numeric_columns}")
    logger.debug(f"Valid rows remaining: {len(df)}. Removed {original_rows - len(df)} rows with invalid numeric values")
    return df, numeric_columns
