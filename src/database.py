import sqlite3
from pathlib import Path


def get_connection(db_path):
    """Return a fresh connection with rows accessible by column name."""
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    return connection


def initialize_database(db_path):
    """Create an empty sales table so queries work before any upload.

    Storage.save() later replaces this table with one whose columns come
    from the uploaded CSV.
    """
    connection = get_connection(db_path)
    try:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS finances (
                id INTEGER PRIMARY KEY,
                date TEXT,
                product TEXT,
                category TEXT,
                units_sold INTEGER,
                unit_price REAL,
                revenue REAL,
                cost REAL
            )
            """
        )
        connection.commit()
    finally:
        connection.close()
