"""Tests for the saved transaction listing API endpoint."""

from collections.abc import Iterator
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.main import app
from app.models import ImportBatch, Transaction


@pytest.fixture()
def client() -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


def _seed_transactions(db_session: Session) -> None:
    sample_batch = ImportBatch(
        filename="sample_transactions.csv",
        file_hash="a" * 64,
        source="csv",
        row_count=3,
        total_amount_cents=647450,
    )
    sample_batch.transactions = [
        Transaction(
            row_number=1,
            transaction_date=date(2026, 12, 1),
            description="Office supplies",
            amount_cents=150000,
            currency="BDT",
            reference="TXN001",
        ),
        Transaction(
            row_number=2,
            transaction_date=date(2026, 12, 2),
            description="Client payment",
            amount_cents=500000,
            currency="BDT",
            reference="TXN002",
        ),
        Transaction(
            row_number=3,
            transaction_date=date(2026, 12, 3),
            description="Software subscription",
            amount_cents=-2550,
            currency="BDT",
            reference="TXN003",
        ),
    ]
    extra_batch = ImportBatch(
        filename="december_extra.csv",
        file_hash="b" * 64,
        source="csv",
        row_count=1,
        total_amount_cents=-500,
    )
    extra_batch.transactions = [
        Transaction(
            row_number=1,
            transaction_date=date(2026, 12, 3),
            description="Late fee",
            amount_cents=-500,
            currency="USD",
            reference=None,
        ),
    ]
    db_session.add_all([sample_batch, extra_batch])
    db_session.commit()


def test_list_transactions_empty_database(
    client: TestClient,
    db_session: Session,
) -> None:
    response = client.get("/api/transactions")

    assert response.status_code == 200
    assert response.json() == {
        "items": [],
        "total": 0,
        "limit": 50,
        "offset": 0,
    }
    assert db_session.query(ImportBatch).count() == 0
    assert db_session.query(Transaction).count() == 0


def test_list_transactions_returns_saved_rows_newest_first(
    client: TestClient,
    db_session: Session,
) -> None:
    _seed_transactions(db_session)

    response = client.get("/api/transactions")

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 4
    assert body["limit"] == 50
    assert body["offset"] == 0
    assert [item["description"] for item in body["items"]] == [
        "Late fee",
        "Software subscription",
        "Client payment",
        "Office supplies",
    ]

    first = body["items"][0]
    assert first["batch_id"] > 0
    assert first["batch_filename"] == "december_extra.csv"
    assert first["row_number"] == 1
    assert first["transaction_date"] == "2026-12-03"
    assert first["amount_cents"] == -500
    assert first["currency"] == "USD"
    assert first["reference"] is None
    assert first["created_at"]

    office_supplies = next(item for item in body["items"] if item["reference"] == "TXN001")
    assert office_supplies["batch_filename"] == "sample_transactions.csv"
    assert office_supplies["transaction_date"] == "2026-12-01"
    assert office_supplies["description"] == "Office supplies"
    assert office_supplies["amount_cents"] == 150000
    assert office_supplies["currency"] == "BDT"


def test_list_transactions_paginates_and_reports_total(
    client: TestClient,
    db_session: Session,
) -> None:
    _seed_transactions(db_session)

    first_page = client.get("/api/transactions", params={"limit": 2, "offset": 0})
    assert first_page.status_code == 200
    first_body = first_page.json()
    assert first_body["total"] == 4
    assert first_body["limit"] == 2
    assert first_body["offset"] == 0
    assert [item["description"] for item in first_body["items"]] == [
        "Late fee",
        "Software subscription",
    ]

    second_page = client.get("/api/transactions", params={"limit": 2, "offset": 2})
    assert second_page.status_code == 200
    second_body = second_page.json()
    assert second_body["total"] == 4
    assert second_body["limit"] == 2
    assert second_body["offset"] == 2
    assert [item["description"] for item in second_body["items"]] == [
        "Client payment",
        "Office supplies",
    ]

    beyond_end = client.get("/api/transactions", params={"limit": 2, "offset": 10})
    assert beyond_end.status_code == 200
    assert beyond_end.json() == {
        "items": [],
        "total": 4,
        "limit": 2,
        "offset": 10,
    }


@pytest.mark.parametrize("query", ["limit=0", "limit=101", "offset=-1"])
def test_list_transactions_rejects_invalid_pagination(
    client: TestClient,
    query: str,
) -> None:
    response = client.get(f"/api/transactions?{query}")

    assert response.status_code == 422
