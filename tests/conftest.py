from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import main
from src import DataCache, Storage


@pytest.fixture
def test_storage(tmp_path):
    return Storage(tmp_path / "test_finances.db")


@pytest.fixture
def client(test_storage, monkeypatch):
    monkeypatch.setattr(main, "storage", test_storage)
    monkeypatch.setattr(main, "cache", DataCache())
    with TestClient(main.app) as test_client:
        yield test_client


@pytest.fixture
def sample_csv_bytes():
    return (Path("fixtures") / "sample_sales.csv").read_bytes()


@pytest.fixture
def uploaded_sales(client, sample_csv_bytes):
    response = client.post(
        "/upload", files={"file": ("sample_sales.csv", sample_csv_bytes, "text/csv")}
    )
    assert response.status_code == 200
    return response.json()
