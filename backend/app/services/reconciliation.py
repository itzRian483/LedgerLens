"""Pure deterministic reconciliation matching for incoming payments."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from typing import Literal

FALLBACK_DATE_WINDOW_DAYS = 7

AMBIGUOUS_MULTIPLE_CANDIDATES = "multiple_matching_transactions"
AMBIGUOUS_SHARED_TRANSACTION = "transaction_claimed_by_multiple_expected_payments"

MatchMethod = Literal["reference", "fallback"]


@dataclass(frozen=True, slots=True)
class ExpectedPaymentRecord:
    """An expected payment reduced to the fields needed for matching."""

    id: int
    expected_date: date
    description: str
    amount_cents: int
    currency: str
    reference: str | None


@dataclass(frozen=True, slots=True)
class TransactionRecord:
    """An actual transaction reduced to the fields needed for matching."""

    id: int
    transaction_date: date
    description: str
    amount_cents: int
    currency: str
    reference: str | None


@dataclass(frozen=True, slots=True)
class MatchedPayment:
    """An expected payment paired with exactly one actual transaction."""

    expected_payment: ExpectedPaymentRecord
    transaction: TransactionRecord
    match_method: MatchMethod


@dataclass(frozen=True, slots=True)
class AmountDiscrepancy:
    """A reference-linked actual payment whose amount differs from expected."""

    expected_payment: ExpectedPaymentRecord
    transaction: TransactionRecord
    difference_cents: int


@dataclass(frozen=True, slots=True)
class AmbiguousPayment:
    """An expected payment that cannot be matched to exactly one actual transaction."""

    expected_payment: ExpectedPaymentRecord
    reason: str
    candidates: tuple[TransactionRecord, ...]


@dataclass(frozen=True, slots=True)
class ReconciliationResult:
    """Grouped, deterministic reconciliation results."""

    matched: list[MatchedPayment]
    amount_discrepancies: list[AmountDiscrepancy]
    missing: list[ExpectedPaymentRecord]
    ambiguous: list[AmbiguousPayment]
    unmatched_transactions: list[TransactionRecord]


def _expected_key(record: ExpectedPaymentRecord) -> tuple[date, int]:
    return (record.expected_date, record.id)


def _transaction_key(record: TransactionRecord) -> tuple[date, int]:
    return (record.transaction_date, record.id)


def _normalize_reference(reference: str | None) -> str | None:
    if reference is None:
        return None
    cleaned = reference.strip()
    return cleaned.casefold() if cleaned else None


def _claimants(
    candidates_by_expected: dict[int, list[TransactionRecord]],
) -> dict[int, set[int]]:
    """Map each actual transaction ID to the expected payments claiming it."""
    claimants: dict[int, set[int]] = {}
    for expected_id, candidates in candidates_by_expected.items():
        for transaction in candidates:
            claimants.setdefault(transaction.id, set()).add(expected_id)
    return claimants


def _ambiguous_expected_ids(
    candidates_by_expected: dict[int, list[TransactionRecord]],
    claimants: dict[int, set[int]],
) -> set[int]:
    """Return expected IDs with multiple candidates or a shared actual transaction."""
    ambiguous_ids = {
        expected_id
        for expected_id, candidates in candidates_by_expected.items()
        if len(candidates) > 1
    }
    for expected_ids in claimants.values():
        if len(expected_ids) > 1:
            ambiguous_ids.update(expected_ids)
    return ambiguous_ids


def _ambiguity_reason(candidates: list[TransactionRecord]) -> str:
    if len(candidates) > 1:
        return AMBIGUOUS_MULTIPLE_CANDIDATES
    return AMBIGUOUS_SHARED_TRANSACTION


def reconcile_payments(
    expected_payments: Iterable[ExpectedPaymentRecord],
    transactions: Iterable[TransactionRecord],
) -> ReconciliationResult:
    """Match expected incoming payments against actual transactions.

    Matching runs in two global phases: reference matching, then conservative
    fallback matching. Actual transactions involved in any reference claim are
    reserved so ambiguous candidates cannot be reused by fallback.
    """
    expected_sorted = sorted(expected_payments, key=_expected_key)
    transactions_sorted = sorted(transactions, key=_transaction_key)

    positive_expected = [item for item in expected_sorted if item.amount_cents > 0]
    positive_transactions = [
        item for item in transactions_sorted if item.amount_cents > 0
    ]

    reference_candidates: dict[int, list[TransactionRecord]] = {}
    for expected in positive_expected:
        expected_reference = _normalize_reference(expected.reference)
        if expected_reference is None:
            continue

        candidates = [
            transaction
            for transaction in positive_transactions
            if transaction.currency == expected.currency
            and _normalize_reference(transaction.reference) == expected_reference
        ]
        if candidates:
            candidates.sort(key=_transaction_key)
            reference_candidates[expected.id] = candidates

    reference_claimants = _claimants(reference_candidates)
    reference_ambiguous_ids = _ambiguous_expected_ids(
        reference_candidates,
        reference_claimants,
    )
    reserved_transaction_ids = set(reference_claimants)

    matched: list[MatchedPayment] = []
    discrepancies: list[AmountDiscrepancy] = []
    ambiguous: list[AmbiguousPayment] = []
    resolved_expected_ids: set[int] = set()

    for expected in positive_expected:
        candidates = reference_candidates.get(expected.id)
        if candidates is None:
            continue

        resolved_expected_ids.add(expected.id)
        if expected.id in reference_ambiguous_ids:
            ambiguous.append(
                AmbiguousPayment(
                    expected_payment=expected,
                    reason=_ambiguity_reason(candidates),
                    candidates=tuple(candidates),
                )
            )
            continue

        transaction = candidates[0]
        if transaction.amount_cents == expected.amount_cents:
            matched.append(
                MatchedPayment(
                    expected_payment=expected,
                    transaction=transaction,
                    match_method="reference",
                )
            )
        else:
            discrepancies.append(
                AmountDiscrepancy(
                    expected_payment=expected,
                    transaction=transaction,
                    difference_cents=transaction.amount_cents - expected.amount_cents,
                )
            )

    fallback_available = [
        transaction
        for transaction in positive_transactions
        if transaction.id not in reserved_transaction_ids
    ]
    fallback_candidates: dict[int, list[TransactionRecord]] = {}
    for expected in positive_expected:
        if expected.id in resolved_expected_ids:
            continue

        expected_reference = _normalize_reference(expected.reference)
        candidates: list[TransactionRecord] = []
        for transaction in fallback_available:
            if transaction.currency != expected.currency:
                continue
            if transaction.amount_cents != expected.amount_cents:
                continue

            day_difference = abs(
                (transaction.transaction_date - expected.expected_date).days
            )
            if day_difference > FALLBACK_DATE_WINDOW_DAYS:
                continue

            transaction_reference = _normalize_reference(transaction.reference)
            if expected_reference is not None and transaction_reference is not None:
                continue
            candidates.append(transaction)

        if candidates:
            candidates.sort(key=_transaction_key)
            fallback_candidates[expected.id] = candidates

    fallback_claimants = _claimants(fallback_candidates)
    fallback_ambiguous_ids = _ambiguous_expected_ids(
        fallback_candidates,
        fallback_claimants,
    )

    for expected in positive_expected:
        if expected.id in resolved_expected_ids:
            continue

        candidates = fallback_candidates.get(expected.id)
        if candidates is None:
            continue

        resolved_expected_ids.add(expected.id)
        if expected.id in fallback_ambiguous_ids:
            ambiguous.append(
                AmbiguousPayment(
                    expected_payment=expected,
                    reason=_ambiguity_reason(candidates),
                    candidates=tuple(candidates),
                )
            )
            continue

        matched.append(
            MatchedPayment(
                expected_payment=expected,
                transaction=candidates[0],
                match_method="fallback",
            )
        )

    missing = [
        expected
        for expected in expected_sorted
        if expected.id not in resolved_expected_ids
    ]

    assigned_transaction_ids = {
        item.transaction.id for item in matched
    } | {
        item.transaction.id for item in discrepancies
    }
    unmatched_transactions = [
        transaction
        for transaction in transactions_sorted
        if transaction.id not in assigned_transaction_ids
    ]

    matched.sort(key=lambda item: _expected_key(item.expected_payment))
    discrepancies.sort(key=lambda item: _expected_key(item.expected_payment))
    ambiguous.sort(key=lambda item: _expected_key(item.expected_payment))
    missing.sort(key=_expected_key)
    unmatched_transactions.sort(key=_transaction_key)

    return ReconciliationResult(
        matched=matched,
        amount_discrepancies=discrepancies,
        missing=missing,
        ambiguous=ambiguous,
        unmatched_transactions=unmatched_transactions,
    )
