"""Tests for the read-only payment reconciliation API endpoint."""

from collections.abc import Iterator
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.main import app
from app.models import ExpectedPayment, ImportBatch, Transaction


@pytest.fixture()
def client() -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


def _transaction(
    row_number: int,
    *,
    day: int,
    description: str,
    amount_cents: int,
    currency: str,
    reference: str | None,
) -> Transaction:
    return Transaction(
        row_number=row_number,
        transaction_date=date(2026, 12, day),
        description=description,
        amount_cents=amount_cents,
        currency=currency,
        reference=reference,
    )


def _seed_reconciliation_data(db_session: Session) -> None:
    expected_payments = [
        ExpectedPayment(
            expected_date=date(2026, 12, 1),
            description="Office supplies",
            amount_cents=150000,
            currency="BDT",
            reference="REF-MATCH",
        ),
        ExpectedPayment(
            expected_date=date(2026, 12, 5),
            description="Consulting retainer",
            amount_cents=50000,
            currency="USD",
            reference=None,
        ),
        ExpectedPayment(
            expected_date=date(2026, 12, 2),
            description="Client payment",
            amount_cents=500000,
            currency="BDT",
            reference="REF-DIFF",
        ),
        ExpectedPayment(
            expected_date=date(2026, 12, 8),
            description="Awaiting invoice",
            amount_cents=75000,
            currency="USD",
            reference="REF-MISSING",
        ),
        ExpectedPayment(
            expected_date=date(2026, 12, 9),
            description="Duplicate reference expected",
            amount_cents=30000,
            currency="USD",
            reference="REF-DUP",
        ),
        ExpectedPayment(
            expected_date=date(2026, 12, 3),
            description="Overpaid invoice",
            amount_cents=20000,
            currency="USD",
            reference="REF-OVER",
        ),
    ]
    bdt_transactions = [
        _transaction(
            1,
            day=2,
            description="Office supplies received",
            amount_cents=150000,
            currency="BDT",
            reference="REF-MATCH",
        ),
        _transaction(
            2,
            day=3,
            description="Client payment received",
            amount_cents=490000,
            currency="BDT",
            reference="REF-DIFF",
        ),
    ]
    usd_transactions = [
        _transaction(
            1,
            day=11,
            description="Unrelated positive receipt",
            amount_cents=12345,
            currency="USD",
            reference=None,
        ),
        _transaction(
            2,
            day=7,
            description="Consulting retainer received",
            amount_cents=50000,
            currency="USD",
            reference=None,
        ),
        _transaction(
            3,
            day=4,
            description="Bank charge",
            amount_cents=-5000,
            currency="USD",
            reference=None,
        ),
        _transaction(
            4,
            day=9,
            description="Duplicate receipt A",
            amount_cents=30000,
            currency="USD",
            reference="REF-DUP",
        ),
        _transaction(
            5,
            day=4,
            description="Overpaid invoice receipt",
            amount_cents=22500,
            currency="USD",
            reference="REF-OVER",
        ),
        _transaction(
            6,
            day=6,
            description="Zero-value adjustment",
            amount_cents=0,
            currency="USD",
            reference=None,
        ),
        _transaction(
            7,
            day=10,
            description="Duplicate receipt B",
            amount_cents=30000,
            currency="USD",
            reference="REF-DUP",
        ),
    ]
    db_session.add_all(
        [
            *expected_payments,
            ImportBatch(
                filename="december_bdt.csv",
                file_hash="c" * 64,
                source="csv",
                row_count=len(bdt_transactions),
                total_amount_cents=sum(
                    transaction.amount_cents for transaction in bdt_transactions
                ),
                transactions=bdt_transactions,
            ),
            ImportBatch(
                filename="december_usd.csv",
                file_hash="d" * 64,
                source="csv",
                row_count=len(usd_transactions),
                total_amount_cents=sum(
                    transaction.amount_cents for transaction in usd_transactions
                ),
                transactions=usd_transactions,
            ),
        ]
    )
    db_session.commit()


@pytest.fixture()
def reconciliation_data(db_session: Session) -> None:
    _seed_reconciliation_data(db_session)


def _snapshot(db_session: Session) -> dict[str, list[tuple[object, ...]]]:
    batches = (
        db_session.execute(select(ImportBatch).order_by(ImportBatch.id))
        .scalars()
        .all()
    )
    expected_payments = (
        db_session.execute(select(ExpectedPayment).order_by(ExpectedPayment.id))
        .scalars()
        .all()
    )
    transactions = (
        db_session.execute(select(Transaction).order_by(Transaction.id))
        .scalars()
        .all()
    )
    return {
        "batches": [
            (
                row.id,
                row.filename,
                row.file_hash,
                row.source,
                row.row_count,
                row.total_amount_cents,
                row.created_at,
            )
            for row in batches
        ],
        "expected_payments": [
            (
                row.id,
                row.expected_date,
                row.description,
                row.amount_cents,
                row.currency,
                row.reference,
                row.created_at,
            )
            for row in expected_payments
        ],
        "transactions": [
            (
                row.id,
                row.batch_id,
                row.row_number,
                row.transaction_date,
                row.description,
                row.amount_cents,
                row.currency,
                row.reference,
                row.created_at,
            )
            for row in transactions
        ],
    }


def test_reconciliation_empty_database(
    client: TestClient,
    db_session: Session,
) -> None:
    response = client.get("/api/reconciliation")

    assert response.status_code == 200
    assert response.json() == {
        "summary": {
            "expected_payment_count": 0,
            "matched_count": 0,
            "discrepancy_count": 0,
            "missing_count": 0,
            "ambiguous_count": 0,
            "unmatched_transaction_count": 0,
        },
        "matched": [],
        "amount_discrepancies": [],
        "missing": [],
        "ambiguous": [],
        "unmatched_transactions": [],
    }
    assert _snapshot(db_session) == {
        "batches": [],
        "expected_payments": [],
        "transactions": [],
    }


def test_reconciliation_returns_matched_payments_with_methods(
    client: TestClient,
    reconciliation_data: None,
) -> None:
    response = client.get("/api/reconciliation")

    assert response.status_code == 200
    body = response.json()
    assert [item["expected_payment"]["description"] for item in body["matched"]] == [
        "Office supplies",
        "Consulting retainer",
    ]

    reference_match, fallback_match = body["matched"]
    assert reference_match["match_method"] == "reference"
    assert reference_match["difference_cents"] == 0
    assert reference_match["expected_payment"]["id"] > 0
    assert reference_match["expected_payment"]["expected_date"] == "2026-12-01"
    assert reference_match["expected_payment"]["description"] == "Office supplies"
    assert reference_match["expected_payment"]["amount_cents"] == 150000
    assert reference_match["expected_payment"]["currency"] == "BDT"
    assert reference_match["expected_payment"]["reference"] == "REF-MATCH"
    assert reference_match["transaction"]["id"] > 0
    assert reference_match["transaction"]["transaction_date"] == "2026-12-02"
    assert reference_match["transaction"]["description"] == "Office supplies received"
    assert reference_match["transaction"]["amount_cents"] == 150000
    assert reference_match["transaction"]["currency"] == "BDT"
    assert reference_match["transaction"]["reference"] == "REF-MATCH"

    assert fallback_match["match_method"] == "fallback"
    assert fallback_match["difference_cents"] == 0
    assert fallback_match["expected_payment"]["reference"] is None
    assert fallback_match["transaction"]["reference"] is None
    assert fallback_match["transaction"]["amount_cents"] == 50000


def test_reconciliation_returns_signed_amount_discrepancies(
    client: TestClient,
    reconciliation_data: None,
) -> None:
    response = client.get("/api/reconciliation")

    assert response.status_code == 200
    discrepancies = response.json()["amount_discrepancies"]
    assert [item["expected_payment"]["reference"] for item in discrepancies] == [
        "REF-DIFF",
        "REF-OVER",
    ]

    negative, positive = discrepancies
    assert negative["match_method"] == "reference"
    assert negative["expected_payment"]["amount_cents"] == 500000
    assert negative["transaction"]["amount_cents"] == 490000
    assert negative["difference_cents"] == -10000

    assert positive["match_method"] == "reference"
    assert positive["expected_payment"]["amount_cents"] == 20000
    assert positive["transaction"]["amount_cents"] == 22500
    assert positive["difference_cents"] == 2500


def test_reconciliation_returns_missing_and_ambiguous_records(
    client: TestClient,
    reconciliation_data: None,
) -> None:
    response = client.get("/api/reconciliation")

    assert response.status_code == 200
    body = response.json()

    assert len(body["missing"]) == 1
    missing = body["missing"][0]
    assert missing["expected_date"] == "2026-12-08"
    assert missing["description"] == "Awaiting invoice"
    assert missing["amount_cents"] == 75000
    assert missing["currency"] == "USD"
    assert missing["reference"] == "REF-MISSING"

    assert len(body["ambiguous"]) == 1
    ambiguous = body["ambiguous"][0]
    assert ambiguous["expected_payment"]["description"] == "Duplicate reference expected"
    assert ambiguous["expected_payment"]["reference"] == "REF-DUP"
    assert ambiguous["reason"] == "multiple_matching_transactions"
    assert [
        candidate["description"] for candidate in ambiguous["candidates"]
    ] == ["Duplicate receipt A", "Duplicate receipt B"]
    assert [
        candidate["transaction_date"] for candidate in ambiguous["candidates"]
    ] == ["2026-12-09", "2026-12-10"]


def test_reconciliation_returns_unmatched_transactions_in_order(
    client: TestClient,
    reconciliation_data: None,
) -> None:
    response = client.get("/api/reconciliation")

    assert response.status_code == 200
    unmatched = response.json()["unmatched_transactions"]
    assert [item["description"] for item in unmatched] == [
        "Bank charge",
        "Zero-value adjustment",
        "Duplicate receipt A",
        "Duplicate receipt B",
        "Unrelated positive receipt",
    ]
    assert [item["transaction_date"] for item in unmatched] == [
        "2026-12-04",
        "2026-12-06",
        "2026-12-09",
        "2026-12-10",
        "2026-12-11",
    ]
    assert [item["amount_cents"] for item in unmatched] == [
        -5000,
        0,
        30000,
        30000,
        12345,
    ]


def test_reconciliation_summary_counts_match_group_lengths(
    client: TestClient,
    reconciliation_data: None,
) -> None:
    response = client.get("/api/reconciliation")

    assert response.status_code == 200
    body = response.json()
    summary = body["summary"]
    assert summary == {
        "expected_payment_count": 6,
        "matched_count": len(body["matched"]),
        "discrepancy_count": len(body["amount_discrepancies"]),
        "missing_count": len(body["missing"]),
        "ambiguous_count": len(body["ambiguous"]),
        "unmatched_transaction_count": len(body["unmatched_transactions"]),
    }
    assert summary["matched_count"] == 2
    assert summary["discrepancy_count"] == 2
    assert summary["missing_count"] == 1
    assert summary["ambiguous_count"] == 1
    assert summary["unmatched_transaction_count"] == 5
    assert (
        summary["matched_count"]
        + summary["discrepancy_count"]
        + summary["missing_count"]
        + summary["ambiguous_count"]
        == summary["expected_payment_count"]
    )


def test_reconciliation_is_read_only_across_repeated_requests(
    client: TestClient,
    db_session: Session,
    reconciliation_data: None,
) -> None:
    db_session.expire_all()
    before = _snapshot(db_session)

    first_response = client.get("/api/reconciliation")
    second_response = client.get("/api/reconciliation")

    assert first_response.status_code == 200
    assert second_response.status_code == 200
    assert first_response.json() == second_response.json()
    assert first_response.json()["summary"]["expected_payment_count"] == 6

    db_session.expire_all()
    assert _snapshot(db_session) == before
