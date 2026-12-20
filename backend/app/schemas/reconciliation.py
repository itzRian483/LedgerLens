"""Response schemas for the payment reconciliation endpoint."""

from datetime import date
from typing import Literal

from pydantic import BaseModel

MatchMethod = Literal["reference", "fallback"]


class ReconciliationExpectedPayment(BaseModel):
    """Expected incoming payment details shown in reconciliation results."""

    id: int
    expected_date: date
    description: str
    amount_cents: int
    currency: str
    reference: str | None


class ReconciliationTransaction(BaseModel):
    """Actual transaction details shown in reconciliation results."""

    id: int
    transaction_date: date
    description: str
    amount_cents: int
    currency: str
    reference: str | None


class ReconciliationMatchedItem(BaseModel):
    """An expected payment uniquely matched to an actual transaction."""

    expected_payment: ReconciliationExpectedPayment
    transaction: ReconciliationTransaction
    match_method: MatchMethod
    difference_cents: int


class ReconciliationDiscrepancyItem(BaseModel):
    """A reference-linked match whose actual amount differs from expected."""

    expected_payment: ReconciliationExpectedPayment
    transaction: ReconciliationTransaction
    match_method: MatchMethod
    difference_cents: int


class ReconciliationAmbiguousItem(BaseModel):
    """An expected payment with multiple candidates or a shared actual transaction."""

    expected_payment: ReconciliationExpectedPayment
    reason: str
    candidates: list[ReconciliationTransaction]


class ReconciliationSummary(BaseModel):
    """Counts derived from the grouped reconciliation results."""

    expected_payment_count: int
    matched_count: int
    discrepancy_count: int
    missing_count: int
    ambiguous_count: int
    unmatched_transaction_count: int


class ReconciliationResponse(BaseModel):
    """Grouped reconciliation results and summary counts."""

    summary: ReconciliationSummary
    matched: list[ReconciliationMatchedItem]
    amount_discrepancies: list[ReconciliationDiscrepancyItem]
    missing: list[ReconciliationExpectedPayment]
    ambiguous: list[ReconciliationAmbiguousItem]
    unmatched_transactions: list[ReconciliationTransaction]
