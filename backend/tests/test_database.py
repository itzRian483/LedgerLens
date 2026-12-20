"""Tests for SQLite database configuration, models, and foreign-key cascades."""

import os
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import delete, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import database
from app.models import ExpectedPayment, ImportBatch, Transaction


def test_empty_database_url_falls_back_to_default(monkeypatch: pytest.MonkeyPatch) -> None:
    """Empty or whitespace DATABASE_URL falls back to DEFAULT_DATABASE_URL."""
    monkeypatch.setenv("DATABASE_URL", "")
    assert database.resolve_database_url() == database.DEFAULT_DATABASE_URL

    monkeypatch.setenv("DATABASE_URL", "   ")
    assert database.resolve_database_url() == database.DEFAULT_DATABASE_URL


def test_sqlite_driver_url_enables_foreign_keys(tmp_path: Path) -> None:
    """SQLite URLs with explicit driver suffixes still enable foreign keys."""
    db_path = tmp_path / "driver_scheme.db"
    custom_engine = database.create_db_engine(f"sqlite+pysqlite:///{db_path}")
    try:
        with custom_engine.connect() as conn:
            fk_enabled = conn.execute(text("PRAGMA foreign_keys")).scalar_one()
        assert fk_enabled == 1
    finally:
        custom_engine.dispose()


def test_test_database_is_isolated_from_dev_database(
    db_session: Session,
    tmp_path: Path,
) -> None:
    """Test engine, SessionLocal, and DATABASE_URL point to tmp_path, not ledgerlens.db."""
    expected_path = (tmp_path / "test_ledgerlens.db").resolve()
    configured_url = os.getenv("DATABASE_URL")
    active_db_file = Path(str(database.engine.url.database)).resolve()
    session_db_file = Path(str(db_session.get_bind().url.database)).resolve()

    assert configured_url == f"sqlite:///{tmp_path / 'test_ledgerlens.db'}"
    assert active_db_file == expected_path
    assert session_db_file == expected_path
    assert active_db_file.name != "ledgerlens.db"


def test_sqlite_foreign_keys_are_enabled(db_session: Session) -> None:
    """PRAGMA foreign_keys must be enabled on every SQLite connection."""
    result = db_session.execute(text("PRAGMA foreign_keys")).scalar_one()

    assert result == 1


def test_create_import_batch_and_transactions(db_session: Session) -> None:
    """ImportBatch and Transaction persist integer minor units and link cleanly."""
    batch = ImportBatch(
        filename="january_bank.csv",
        file_hash="a" * 64,
        source="bank",
        row_count=2,
        total_amount_cents=12550,
    )
    batch.transactions = [
        Transaction(
            row_number=1,
            transaction_date=date(2026, 1, 10),
            description="Client invoice payment",
            amount_cents=15000,
            currency="USD",
            reference="INV-1001",
        ),
        Transaction(
            row_number=2,
            transaction_date=date(2026, 1, 11),
            description="Processor fee",
            amount_cents=-2450,
            currency="USD",
            reference=None,
        ),
    ]

    db_session.add(batch)
    db_session.commit()

    saved_batch = db_session.execute(
        select(ImportBatch).where(ImportBatch.id == batch.id)
    ).scalar_one()
    saved_txs = db_session.execute(
        select(Transaction)
        .where(Transaction.batch_id == batch.id)
        .order_by(Transaction.row_number)
    ).scalars().all()

    assert saved_batch.filename == "january_bank.csv"
    assert saved_batch.total_amount_cents == 12550
    assert len(saved_txs) == 2
    assert saved_txs[0].amount_cents == 15000
    assert saved_txs[1].amount_cents == -2450
    assert saved_txs[1].reference is None


def test_duplicate_file_hash_is_rejected(db_session: Session) -> None:
    """Unique constraint on file_hash rejects duplicate import batches."""
    duplicate_hash = "c" * 64
    db_session.add(
        ImportBatch(
            filename="first.csv",
            file_hash=duplicate_hash,
            source="bank",
            row_count=1,
            total_amount_cents=1000,
        )
    )
    db_session.commit()

    db_session.add(
        ImportBatch(
            filename="second.csv",
            file_hash=duplicate_hash,
            source="bank",
            row_count=1,
            total_amount_cents=1000,
        )
    )

    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_transaction_requires_existing_batch(db_session: Session) -> None:
    """Foreign key enforcement rejects transactions referencing a missing batch."""
    orphan = Transaction(
        batch_id=99999,
        row_number=1,
        transaction_date=date(2026, 1, 10),
        description="Orphan transaction",
        amount_cents=1000,
        currency="USD",
    )
    db_session.add(orphan)

    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_deleting_import_batch_sql_cascades_to_transactions(db_session: Session) -> None:
    """SQL DELETE on ImportBatch deletes linked Transaction rows via ON DELETE CASCADE."""
    batch = ImportBatch(
        filename="cascade_sql.csv",
        file_hash="b" * 64,
        source="stripe",
        row_count=2,
        total_amount_cents=3000,
    )
    batch.transactions = [
        Transaction(
            row_number=1,
            transaction_date=date(2026, 2, 1),
            description="Charge A",
            amount_cents=1000,
            currency="USD",
        ),
        Transaction(
            row_number=2,
            transaction_date=date(2026, 2, 2),
            description="Charge B",
            amount_cents=2000,
            currency="USD",
        ),
    ]
    db_session.add(batch)
    db_session.commit()
    batch_id = batch.id

    db_session.execute(delete(ImportBatch).where(ImportBatch.id == batch_id))
    db_session.commit()
    db_session.expire_all()

    remaining_batches = db_session.execute(select(ImportBatch)).scalars().all()
    remaining_txs = db_session.execute(select(Transaction)).scalars().all()

    assert remaining_batches == []
    assert remaining_txs == []


def test_deleting_import_batch_orm_cascades_to_transactions(db_session: Session) -> None:
    """ORM session.delete(batch) deletes linked Transaction rows cleanly."""
    batch = ImportBatch(
        filename="cascade_orm.csv",
        file_hash="d" * 64,
        source="ledger",
        row_count=2,
        total_amount_cents=5000,
    )
    batch.transactions = [
        Transaction(
            row_number=1,
            transaction_date=date(2026, 3, 1),
            description="Payment 1",
            amount_cents=2000,
            currency="USD",
        ),
        Transaction(
            row_number=2,
            transaction_date=date(2026, 3, 2),
            description="Payment 2",
            amount_cents=3000,
            currency="USD",
        ),
    ]
    db_session.add(batch)
    db_session.commit()

    db_session.delete(batch)
    db_session.commit()
    db_session.expire_all()

    remaining_batches = db_session.execute(select(ImportBatch)).scalars().all()
    remaining_txs = db_session.execute(select(Transaction)).scalars().all()

    assert remaining_batches == []
    assert remaining_txs == []


def test_create_expected_payment(db_session: Session) -> None:
    """ExpectedPayment persists incoming payment details using integer cents."""
    expected_payment = ExpectedPayment(
        expected_date=date(2026, 12, 20),
        description="Client invoice payment",
        amount_cents=12550,
        currency="USD",
        reference="INV-2001",
    )
    db_session.add(expected_payment)
    db_session.commit()

    saved = db_session.execute(
        select(ExpectedPayment).where(ExpectedPayment.id == expected_payment.id)
    ).scalar_one()
    assert saved.expected_date == date(2026, 12, 20)
    assert saved.description == "Client invoice payment"
    assert saved.amount_cents == 12550
    assert saved.currency == "USD"
    assert saved.reference == "INV-2001"
    assert saved.created_at is not None


def test_expected_payment_allows_missing_reference(db_session: Session) -> None:
    """ExpectedPayment reference is optional."""
    expected_payment = ExpectedPayment(
        expected_date=date(2026, 12, 21),
        description="Unreferenced payment",
        amount_cents=5000,
        currency="BDT",
        reference=None,
    )
    db_session.add(expected_payment)
    db_session.commit()

    saved = db_session.execute(
        select(ExpectedPayment).where(ExpectedPayment.id == expected_payment.id)
    ).scalar_one()
    assert saved.reference is None


@pytest.mark.parametrize("invalid_amount_cents", [0, -100])
def test_expected_payment_amount_must_be_positive(
    db_session: Session,
    invalid_amount_cents: int,
) -> None:
    """Database constraint rejects zero and negative expected payment amounts."""
    db_session.add(
        ExpectedPayment(
            expected_date=date(2026, 12, 22),
            description="Invalid expected payment",
            amount_cents=invalid_amount_cents,
            currency="USD",
            reference="INV-INVALID",
        )
    )

    with pytest.raises(IntegrityError):
        db_session.commit()

    db_session.rollback()
    assert db_session.execute(select(ExpectedPayment)).scalars().all() == []
