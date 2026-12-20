"""Tests for expected incoming payment API endpoints."""

from collections.abc import Iterator
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.main import app
from app.models import ExpectedPayment

VALID_CSV = (
    "expected_date,description,amount,currency,reference\n"
    "2026-12-20,Client invoice payment,125.50,USD,INV-2001\n"
    "2026-12-21,Advance receipt,.50,BDT,\n"
)

INVALID_CSV = (
    "expected_date,description,amount,currency\n"
    "2026-12-20,Valid row,125.50,USD\n"
    "2026-12-21,Bad amount,12.345,USD\n"
)


@pytest.fixture()
def client() -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


def _post_csv(
    client: TestClient,
    content: bytes,
    filename: str = "expected_payments.csv",
    content_type: str = "text/csv",
):
    return client.post(
        "/api/expected-payments/import",
        files={"file": (filename, content, content_type)},
    )


def _db_count(db_session: Session) -> int:
    return db_session.execute(select(func.count()).select_from(ExpectedPayment)).scalar_one()


def _manual_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "expected_date": "2026-12-20",
        "description": "Client invoice payment",
        "amount": "125.50",
        "currency": "USD",
        "reference": "INV-2001",
    }
    payload.update(overrides)
    return payload


def _seed_expected_payments(db_session: Session) -> None:
    db_session.add_all(
        [
            ExpectedPayment(
                expected_date=date(2026, 12, 20),
                description="First",
                amount_cents=1000,
                currency="USD",
                reference="FIRST",
            ),
            ExpectedPayment(
                expected_date=date(2026, 12, 21),
                description="Second",
                amount_cents=2000,
                currency="USD",
                reference="SECOND",
            ),
            ExpectedPayment(
                expected_date=date(2026, 12, 21),
                description="Third",
                amount_cents=3000,
                currency="USD",
                reference="THIRD",
            ),
        ]
    )
    db_session.commit()


def test_create_expected_payment_persists_decimal_amount(
    client: TestClient,
    db_session: Session,
) -> None:
    response = client.post(
        "/api/expected-payments",
        json=_manual_payload(
            description="  Client invoice payment  ",
            currency="bdt",
            reference="  INV-2001  ",
        ),
    )

    assert response.status_code == 201
    body = response.json()
    assert body["id"] > 0
    assert body["expected_date"] == "2026-12-20"
    assert body["description"] == "Client invoice payment"
    assert body["amount_cents"] == 12550
    assert body["currency"] == "BDT"
    assert body["reference"] == "INV-2001"
    assert body["created_at"]

    saved = db_session.execute(select(ExpectedPayment)).scalar_one()
    assert saved.id == body["id"]
    assert saved.expected_date == date(2026, 12, 20)
    assert saved.description == "Client invoice payment"
    assert saved.amount_cents == 12550
    assert saved.currency == "BDT"
    assert saved.reference == "INV-2001"


def test_create_expected_payment_accepts_leading_decimal_point_and_no_reference(
    client: TestClient,
    db_session: Session,
) -> None:
    payload = _manual_payload(amount=".50", currency="usd")
    payload.pop("reference")

    response = client.post("/api/expected-payments", json=payload)

    assert response.status_code == 201
    body = response.json()
    assert body["amount_cents"] == 50
    assert body["currency"] == "USD"
    assert body["reference"] is None
    assert _db_count(db_session) == 1


@pytest.mark.parametrize(
    "invalid_amount",
    ["", "0", "0.00", "-1.00", "12.345", "1,000.00", "abc", "92233720368547758.08"],
)
def test_create_expected_payment_rejects_invalid_amounts(
    client: TestClient,
    db_session: Session,
    invalid_amount: str,
) -> None:
    response = client.post(
        "/api/expected-payments",
        json=_manual_payload(amount=invalid_amount),
    )

    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["message"] == "Expected payment validation failed."
    assert [error["field"] for error in detail["errors"]] == ["amount"]
    assert _db_count(db_session) == 0


@pytest.mark.parametrize(
    ("overrides", "expected_field"),
    [
        ({"currency": "EUR"}, "currency"),
        ({"currency": "  "}, "currency"),
        ({"description": "   "}, "description"),
        ({"description": "x" * 501}, "description"),
        ({"reference": "r" * 256}, "reference"),
    ],
)
def test_create_expected_payment_validates_business_fields(
    client: TestClient,
    db_session: Session,
    overrides: dict[str, object],
    expected_field: str,
) -> None:
    response = client.post(
        "/api/expected-payments",
        json=_manual_payload(**overrides),
    )

    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["message"] == "Expected payment validation failed."
    assert [error["field"] for error in detail["errors"]] == [expected_field]
    assert _db_count(db_session) == 0


@pytest.mark.parametrize(
    "overrides",
    [
        {"expected_date": "2026-13-40"},
        {"amount": 125.5},
    ],
)
def test_create_expected_payment_rejects_invalid_schema_input(
    client: TestClient,
    db_session: Session,
    overrides: dict[str, object],
) -> None:
    response = client.post(
        "/api/expected-payments",
        json=_manual_payload(**overrides),
    )

    assert response.status_code == 422
    assert _db_count(db_session) == 0


def test_list_expected_payments_empty_database(
    client: TestClient,
    db_session: Session,
) -> None:
    response = client.get("/api/expected-payments")

    assert response.status_code == 200
    assert response.json() == {
        "items": [],
        "total": 0,
        "limit": 50,
        "offset": 0,
    }
    assert _db_count(db_session) == 0


def test_list_expected_payments_orders_and_paginates(
    client: TestClient,
    db_session: Session,
) -> None:
    _seed_expected_payments(db_session)

    first_page = client.get("/api/expected-payments", params={"limit": 2, "offset": 0})
    assert first_page.status_code == 200
    first_body = first_page.json()
    assert first_body["total"] == 3
    assert first_body["limit"] == 2
    assert first_body["offset"] == 0
    assert [item["description"] for item in first_body["items"]] == ["Third", "Second"]

    second_page = client.get("/api/expected-payments", params={"limit": 2, "offset": 2})
    assert second_page.status_code == 200
    second_body = second_page.json()
    assert [item["description"] for item in second_body["items"]] == ["First"]

    beyond_end = client.get("/api/expected-payments", params={"limit": 2, "offset": 10})
    assert beyond_end.status_code == 200
    assert beyond_end.json() == {
        "items": [],
        "total": 3,
        "limit": 2,
        "offset": 10,
    }


@pytest.mark.parametrize("query", ["limit=0", "limit=101", "offset=-1"])
def test_list_expected_payments_rejects_invalid_pagination(
    client: TestClient,
    query: str,
) -> None:
    response = client.get(f"/api/expected-payments?{query}")

    assert response.status_code == 422


def test_import_expected_payments_csv_persists_all_valid_rows(
    client: TestClient,
    db_session: Session,
) -> None:
    response = _post_csv(client, VALID_CSV.encode())

    assert response.status_code == 201
    body = response.json()
    assert body["imported_count"] == 2
    assert len(body["items"]) == 2

    first, second = body["items"]
    assert first["expected_date"] == "2026-12-20"
    assert first["description"] == "Client invoice payment"
    assert first["amount_cents"] == 12550
    assert first["currency"] == "USD"
    assert first["reference"] == "INV-2001"
    assert second["expected_date"] == "2026-12-21"
    assert second["description"] == "Advance receipt"
    assert second["amount_cents"] == 50
    assert second["currency"] == "BDT"
    assert second["reference"] is None

    saved = db_session.execute(select(ExpectedPayment).order_by(ExpectedPayment.id)).scalars().all()
    assert [row.amount_cents for row in saved] == [12550, 50]
    assert [row.currency for row in saved] == ["USD", "BDT"]


def test_import_expected_payments_defaults_to_usd_without_currency_column(
    client: TestClient,
    db_session: Session,
) -> None:
    content = (
        b"expected_date,description,amount\n"
        b"2026-12-20,Payment without currency column,10.00\n"
    )

    response = _post_csv(client, content)

    assert response.status_code == 201
    body = response.json()
    assert body["imported_count"] == 1
    assert body["items"][0]["currency"] == "USD"
    assert body["items"][0]["amount_cents"] == 1000
    assert _db_count(db_session) == 1


def test_import_expected_payments_rejects_blank_currency_cell_when_column_present(
    client: TestClient,
    db_session: Session,
) -> None:
    content = (
        b"expected_date,description,amount,currency\n"
        b"2026-12-20,Missing currency,10.00,\n"
    )

    response = _post_csv(client, content)

    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["message"] == "Expected payment CSV validation failed. Nothing was imported."
    assert detail["total_rows"] == 1
    assert detail["valid_row_count"] == 0
    assert detail["errors"] == [
        {
            "row_number": 1,
            "field": "currency",
            "message": "Currency is required.",
        }
    ]
    assert _db_count(db_session) == 0


def test_import_expected_payments_invalid_csv_saves_nothing(
    client: TestClient,
    db_session: Session,
) -> None:
    response = _post_csv(client, INVALID_CSV.encode())

    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["message"] == "Expected payment CSV validation failed. Nothing was imported."
    assert detail["total_rows"] == 2
    assert detail["valid_row_count"] == 1
    assert detail["errors"] == [
        {
            "row_number": 2,
            "field": "amount",
            "message": "Amount cannot have more than two decimal places.",
        }
    ]
    assert _db_count(db_session) == 0


@pytest.mark.parametrize(
    ("invalid_row", "expected_field"),
    [
        ("2026-12-20,Bad amount,12.345,USD,", "amount"),
        ("2026-12-20,Zero amount,0.00,USD,", "amount"),
        ("2026-12-20,Negative amount,-5.00,USD,", "amount"),
        ("2026-12-20,Bad currency,10.00,EUR,", "currency"),
        ("not-a-date,Bad date,10.00,USD,", "expected_date"),
        ("2026-12-20,,10.00,USD,", "description"),
        ("2026-12-20,Too many fields,10.00,USD,,extra", "row"),
    ],
)
def test_import_expected_payments_rejects_any_invalid_row_atomically(
    client: TestClient,
    db_session: Session,
    invalid_row: str,
    expected_field: str,
) -> None:
    content = (
        "expected_date,description,amount,currency,reference\n"
        "2026-12-19,Valid row,25.00,USD,VALID-1\n"
        f"{invalid_row}\n"
    ).encode()

    response = _post_csv(client, content)

    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["total_rows"] == 2
    assert detail["valid_row_count"] == 1
    assert [error["field"] for error in detail["errors"]] == [expected_field]
    assert _db_count(db_session) == 0


@pytest.mark.parametrize(
    ("filename", "content", "expected_field"),
    [
        (
            "expected_payments.txt",
            b"expected_date,description,amount\n2026-12-20,Valid,1.00\n",
            "file",
        ),
        ("expected_payments.csv", b"", "file"),
        (
            "expected_payments.csv",
            b"expected_date,description\n2026-12-20,Missing amount\n",
            "headers",
        ),
        ("expected_payments.csv", b"expected_date,description,amount\n", "file"),
        (
            "expected_payments.csv",
            b"expected_date,description,amount\n2026-12-20,\xff\xfe,1.00\n",
            "file",
        ),
    ],
)
def test_import_expected_payments_rejects_file_level_errors(
    client: TestClient,
    db_session: Session,
    filename: str,
    content: bytes,
    expected_field: str,
) -> None:
    response = _post_csv(client, content, filename=filename)

    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["message"] == "Expected payment CSV validation failed. Nothing was imported."
    assert len(detail["errors"]) == 1
    assert detail["errors"][0]["field"] == expected_field
    assert _db_count(db_session) == 0


def test_import_expected_payments_accepts_generic_upload_content_type(
    client: TestClient,
    db_session: Session,
) -> None:
    content = (
        b"expected_date,description,amount\n"
        b"2026-12-20,Generic browser upload,10.00\n"
    )

    response = _post_csv(client, content, content_type="application/octet-stream")

    assert response.status_code == 201
    assert response.json()["imported_count"] == 1
    assert _db_count(db_session) == 1


def test_import_expected_payments_rolls_back_entire_import_on_insert_failure(
    client: TestClient,
    db_session: Session,
) -> None:
    engine = db_session.get_bind()
    with engine.begin() as connection:
        connection.execute(
            text(
                "CREATE TRIGGER fail_expected_payment_insert "
                "BEFORE INSERT ON expected_payments "
                "BEGIN SELECT RAISE(ABORT, 'forced expected payment failure'); END"
            )
        )
    try:
        response = _post_csv(client, VALID_CSV.encode())
    finally:
        with engine.begin() as connection:
            connection.execute(text("DROP TRIGGER IF EXISTS fail_expected_payment_insert"))

    assert response.status_code == 500
    assert response.json()["detail"] == (
        "Database error while saving expected payments. Nothing was saved."
    )
    assert _db_count(db_session) == 0
