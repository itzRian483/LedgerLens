"""Tests for the CSV import API endpoints."""

import hashlib
from collections.abc import Iterator
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.main import app
from app.models import ImportBatch, Transaction

VALID_CSV = (
    "date,description,amount,currency,reference\n"
    "2026-01-10,Client invoice payment,125.50,USD,INV-1001\n"
    "2026-01-11,Refund,-25.00,USD,\n"
)

INVALID_CSV = (
    "date,description,amount,currency\n"
    "2026-01-10,Valid row,125.50,USD\n"
    "2026-01-11,Bad amount,12.345,USD\n"
)


@pytest.fixture()
def client() -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


def _post_csv(
    client: TestClient,
    endpoint: str,
    content: bytes,
    filename: str = "january.csv",
    content_type: str = "text/csv",
):
    return client.post(
        endpoint,
        files={"file": (filename, content, content_type)},
    )


def _db_counts(db_session: Session) -> tuple[int, int]:
    batch_count = db_session.execute(select(func.count()).select_from(ImportBatch)).scalar_one()
    transaction_count = db_session.execute(
        select(func.count()).select_from(Transaction)
    ).scalar_one()
    return batch_count, transaction_count


def test_preview_valid_csv_returns_rows_without_database_writes(
    client: TestClient,
    db_session: Session,
) -> None:
    content = VALID_CSV.encode()
    response = _post_csv(client, "/api/imports/preview", content)

    assert response.status_code == 200
    body = response.json()
    assert body["filename"] == "january.csv"
    assert body["file_hash"] == hashlib.sha256(content).hexdigest()
    assert body["is_valid"] is True
    assert body["total_rows"] == 2
    assert body["valid_row_count"] == 2
    assert body["total_amount_cents"] == 10050
    assert body["currency"] == "USD"
    assert body["errors"] == []
    assert body["valid_rows"] == [
        {
            "row_number": 1,
            "transaction_date": "2026-01-10",
            "description": "Client invoice payment",
            "amount_cents": 12550,
            "currency": "USD",
            "reference": "INV-1001",
        },
        {
            "row_number": 2,
            "transaction_date": "2026-01-11",
            "description": "Refund",
            "amount_cents": -2500,
            "currency": "USD",
            "reference": None,
        },
    ]
    assert _db_counts(db_session) == (0, 0)


def test_preview_invalid_csv_returns_validation_results(
    client: TestClient,
    db_session: Session,
) -> None:
    response = _post_csv(client, "/api/imports/preview", INVALID_CSV.encode())

    assert response.status_code == 200
    body = response.json()
    assert body["is_valid"] is False
    assert body["total_rows"] == 2
    assert body["valid_row_count"] == 1
    assert body["total_amount_cents"] == 12550
    assert body["currency"] == "USD"
    assert len(body["valid_rows"]) == 1
    assert body["valid_rows"][0]["row_number"] == 1
    assert body["errors"] == [
        {
            "row_number": 2,
            "field": "amount",
            "message": "Amount cannot have more than two decimal places.",
        }
    ]
    assert _db_counts(db_session) == (0, 0)


def test_confirm_valid_csv_persists_batch_and_transactions(
    client: TestClient,
    db_session: Session,
) -> None:
    content = VALID_CSV.encode()
    response = _post_csv(client, "/api/imports/confirm", content)

    assert response.status_code == 201
    body = response.json()
    batch = body["batch"]
    assert batch["id"] > 0
    assert batch["filename"] == "january.csv"
    assert batch["file_hash"] == hashlib.sha256(content).hexdigest()
    assert batch["source"] == "csv"
    assert batch["row_count"] == 2
    assert batch["total_amount_cents"] == 10050
    assert batch["currency"] == "USD"
    assert batch["created_at"]
    assert body["summary"] == {
        "transaction_count": 2,
        "total_amount_cents": 10050,
        "currency": "USD",
    }

    assert _db_counts(db_session) == (1, 2)
    saved_batch = db_session.execute(select(ImportBatch)).scalar_one()
    saved_transactions = (
        db_session.execute(select(Transaction).order_by(Transaction.row_number)).scalars().all()
    )
    assert saved_batch.id == batch["id"]
    assert saved_batch.filename == "january.csv"
    assert saved_batch.file_hash == batch["file_hash"]
    assert saved_batch.source == "csv"
    assert saved_batch.row_count == 2
    assert saved_batch.total_amount_cents == 10050
    assert [tx.batch_id for tx in saved_transactions] == [saved_batch.id, saved_batch.id]
    assert [tx.row_number for tx in saved_transactions] == [1, 2]
    assert [tx.transaction_date for tx in saved_transactions] == [
        date(2026, 1, 10),
        date(2026, 1, 11),
    ]
    assert [tx.description for tx in saved_transactions] == [
        "Client invoice payment",
        "Refund",
    ]
    assert [tx.amount_cents for tx in saved_transactions] == [12550, -2500]
    assert [tx.currency for tx in saved_transactions] == ["USD", "USD"]
    assert [tx.reference for tx in saved_transactions] == ["INV-1001", None]


def test_confirm_invalid_csv_returns_validation_error_and_persists_nothing(
    client: TestClient,
    db_session: Session,
) -> None:
    response = _post_csv(client, "/api/imports/confirm", INVALID_CSV.encode())

    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["message"] == "CSV validation failed. Nothing was imported."
    assert detail["total_rows"] == 2
    assert detail["valid_row_count"] == 1
    assert detail["errors"] == [
        {
            "row_number": 2,
            "field": "amount",
            "message": "Amount cannot have more than two decimal places.",
        }
    ]
    assert _db_counts(db_session) == (0, 0)


def test_confirm_rejects_duplicate_file_by_hash(
    client: TestClient,
    db_session: Session,
) -> None:
    content = VALID_CSV.encode()
    first_response = _post_csv(client, "/api/imports/confirm", content, filename="january.csv")
    assert first_response.status_code == 201
    batch_id = first_response.json()["batch"]["id"]

    second_response = _post_csv(client, "/api/imports/confirm", content, filename="renamed.csv")

    assert second_response.status_code == 409
    detail = second_response.json()["detail"]
    assert detail["message"] == "This file has already been imported."
    assert detail["batch_id"] == batch_id
    assert detail["file_hash"] == hashlib.sha256(content).hexdigest()
    assert _db_counts(db_session) == (1, 2)


def test_confirm_rolls_back_entire_import_when_transaction_insert_fails(
    client: TestClient,
    db_session: Session,
) -> None:
    engine = db_session.get_bind()
    with engine.begin() as connection:
        connection.execute(
            text(
                "CREATE TRIGGER fail_transaction_insert "
                "BEFORE INSERT ON transactions "
                "BEGIN SELECT RAISE(ABORT, 'forced transaction failure'); END"
            )
        )
    try:
        response = _post_csv(client, "/api/imports/confirm", VALID_CSV.encode())
    finally:
        with engine.begin() as connection:
            connection.execute(text("DROP TRIGGER IF EXISTS fail_transaction_insert"))

    assert response.status_code == 500
    assert response.json()["detail"] == (
        "Database error while saving the import. Nothing was saved."
    )
    assert _db_counts(db_session) == (0, 0)
