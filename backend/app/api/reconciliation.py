"""Read-only payment reconciliation API endpoint."""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import ExpectedPayment, Transaction
from app.schemas.reconciliation import (
    ReconciliationAmbiguousItem,
    ReconciliationDiscrepancyItem,
    ReconciliationExpectedPayment,
    ReconciliationMatchedItem,
    ReconciliationResponse,
    ReconciliationSummary,
    ReconciliationTransaction,
)
from app.services.reconciliation import (
    ExpectedPaymentRecord,
    TransactionRecord,
    reconcile_payments,
)

router = APIRouter(prefix="/api/reconciliation", tags=["reconciliation"])


def _to_expected_record(payment: ExpectedPayment) -> ExpectedPaymentRecord:
    return ExpectedPaymentRecord(
        id=payment.id,
        expected_date=payment.expected_date,
        description=payment.description,
        amount_cents=payment.amount_cents,
        currency=payment.currency,
        reference=payment.reference,
    )


def _to_transaction_record(transaction: Transaction) -> TransactionRecord:
    return TransactionRecord(
        id=transaction.id,
        transaction_date=transaction.transaction_date,
        description=transaction.description,
        amount_cents=transaction.amount_cents,
        currency=transaction.currency,
        reference=transaction.reference,
    )


def _expected_response(record: ExpectedPaymentRecord) -> ReconciliationExpectedPayment:
    return ReconciliationExpectedPayment(
        id=record.id,
        expected_date=record.expected_date,
        description=record.description,
        amount_cents=record.amount_cents,
        currency=record.currency,
        reference=record.reference,
    )


def _transaction_response(record: TransactionRecord) -> ReconciliationTransaction:
    return ReconciliationTransaction(
        id=record.id,
        transaction_date=record.transaction_date,
        description=record.description,
        amount_cents=record.amount_cents,
        currency=record.currency,
        reference=record.reference,
    )


@router.get("", response_model=ReconciliationResponse)
def get_reconciliation(
    db: Annotated[Session, Depends(get_db)],
) -> ReconciliationResponse:
    """Return current read-only reconciliation results and summary counts."""
    expected_payments = db.execute(select(ExpectedPayment)).scalars().all()
    transactions = db.execute(select(Transaction)).scalars().all()
    expected_records = [_to_expected_record(payment) for payment in expected_payments]
    transaction_records = [
        _to_transaction_record(transaction) for transaction in transactions
    ]

    result = reconcile_payments(expected_records, transaction_records)

    matched = [
        ReconciliationMatchedItem(
            expected_payment=_expected_response(item.expected_payment),
            transaction=_transaction_response(item.transaction),
            match_method=item.match_method,
            difference_cents=0,
        )
        for item in result.matched
    ]
    amount_discrepancies = [
        ReconciliationDiscrepancyItem(
            expected_payment=_expected_response(item.expected_payment),
            transaction=_transaction_response(item.transaction),
            match_method="reference",
            difference_cents=item.difference_cents,
        )
        for item in result.amount_discrepancies
    ]
    missing = [_expected_response(item) for item in result.missing]
    ambiguous = [
        ReconciliationAmbiguousItem(
            expected_payment=_expected_response(item.expected_payment),
            reason=item.reason,
            candidates=[
                _transaction_response(candidate) for candidate in item.candidates
            ],
        )
        for item in result.ambiguous
    ]
    unmatched_transactions = [
        _transaction_response(item) for item in result.unmatched_transactions
    ]

    summary = ReconciliationSummary(
        expected_payment_count=len(expected_records),
        matched_count=len(matched),
        discrepancy_count=len(amount_discrepancies),
        missing_count=len(missing),
        ambiguous_count=len(ambiguous),
        unmatched_transaction_count=len(unmatched_transactions),
    )
    return ReconciliationResponse(
        summary=summary,
        matched=matched,
        amount_discrepancies=amount_discrepancies,
        missing=missing,
        ambiguous=ambiguous,
        unmatched_transactions=unmatched_transactions,
    )
