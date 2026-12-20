"""Unit tests for the pure reconciliation matching service."""

from datetime import date

import pytest

from app.services.reconciliation import (
    AMBIGUOUS_MULTIPLE_CANDIDATES,
    AMBIGUOUS_SHARED_TRANSACTION,
    AmbiguousPayment,
    AmountDiscrepancy,
    ExpectedPaymentRecord,
    MatchedPayment,
    TransactionRecord,
    reconcile_payments,
)


def _expected(
    payment_id: int,
    *,
    day: int = 10,
    amount_cents: int = 10000,
    currency: str = "USD",
    reference: str | None = "INV-1",
    description: str = "Expected payment",
) -> ExpectedPaymentRecord:
    return ExpectedPaymentRecord(
        id=payment_id,
        expected_date=date(2026, 1, day),
        description=description,
        amount_cents=amount_cents,
        currency=currency,
        reference=reference,
    )


def _transaction(
    transaction_id: int,
    *,
    day: int = 10,
    amount_cents: int = 10000,
    currency: str = "USD",
    reference: str | None = "INV-1",
    description: str = "Actual payment",
) -> TransactionRecord:
    return TransactionRecord(
        id=transaction_id,
        transaction_date=date(2026, 1, day),
        description=description,
        amount_cents=amount_cents,
        currency=currency,
        reference=reference,
    )


def test_reference_match_normalizes_reference_and_returns_match_method() -> None:
    expected = _expected(1, reference="  inv-1  ")
    transaction = _transaction(10, reference="INV-1")

    result = reconcile_payments([expected], [transaction])

    assert result.matched == [
        MatchedPayment(
            expected_payment=expected,
            transaction=transaction,
            match_method="reference",
        )
    ]
    assert result.amount_discrepancies == []
    assert result.missing == []
    assert result.ambiguous == []
    assert result.unmatched_transactions == []


@pytest.mark.parametrize(
    ("actual_amount_cents", "difference_cents"),
    [(9900, -100), (10100, 100)],
)
def test_reference_match_with_amount_difference_is_discrepancy(
    actual_amount_cents: int,
    difference_cents: int,
) -> None:
    expected = _expected(1)
    transaction = _transaction(10, amount_cents=actual_amount_cents)

    result = reconcile_payments([expected], [transaction])

    assert result.matched == []
    assert result.amount_discrepancies == [
        AmountDiscrepancy(
            expected_payment=expected,
            transaction=transaction,
            difference_cents=difference_cents,
        )
    ]
    assert result.missing == []
    assert result.ambiguous == []
    assert result.unmatched_transactions == []


def test_expected_payment_without_candidate_is_missing() -> None:
    expected = _expected(1)

    result = reconcile_payments([expected], [])

    assert result.matched == []
    assert result.amount_discrepancies == []
    assert result.missing == [expected]
    assert result.ambiguous == []
    assert result.unmatched_transactions == []


@pytest.mark.parametrize(
    ("expected_reference", "transaction_reference"),
    [("INV-1", None), (None, "INV-1")],
)
def test_unique_fallback_matches_when_one_side_has_no_reference(
    expected_reference: str | None,
    transaction_reference: str | None,
) -> None:
    expected = _expected(1, reference=expected_reference)
    transaction = _transaction(10, reference=transaction_reference)

    result = reconcile_payments([expected], [transaction])

    assert result.matched == [
        MatchedPayment(
            expected_payment=expected,
            transaction=transaction,
            match_method="fallback",
        )
    ]
    assert result.missing == []
    assert result.unmatched_transactions == []


def test_fallback_does_not_match_different_non_empty_references() -> None:
    expected = _expected(1, reference="INV-1")
    transaction = _transaction(10, reference="INV-2")

    result = reconcile_payments([expected], [transaction])

    assert result.matched == []
    assert result.missing == [expected]
    assert result.unmatched_transactions == [transaction]


@pytest.mark.parametrize(
    ("day_offset", "should_match"),
    [(-7, True), (7, True), (-8, False), (8, False)],
)
def test_fallback_respects_date_window(day_offset: int, should_match: bool) -> None:
    expected = _expected(1, reference=None)
    transaction = _transaction(10, day=10 + day_offset, reference=None)

    result = reconcile_payments([expected], [transaction])

    if should_match:
        assert result.matched == [
            MatchedPayment(
                expected_payment=expected,
                transaction=transaction,
                match_method="fallback",
            )
        ]
        assert result.missing == []
        assert result.unmatched_transactions == []
    else:
        assert result.matched == []
        assert result.missing == [expected]
        assert result.unmatched_transactions == [transaction]


def test_currency_mismatch_never_matches() -> None:
    expected = _expected(1, currency="USD")
    transaction = _transaction(10, currency="BDT")

    result = reconcile_payments([expected], [transaction])

    assert result.matched == []
    assert result.missing == [expected]
    assert result.unmatched_transactions == [transaction]


def test_multiple_reference_candidates_are_ambiguous() -> None:
    expected = _expected(1)
    first = _transaction(10, day=10)
    second = _transaction(11, day=11)

    result = reconcile_payments([expected], [second, first])

    assert result.matched == []
    assert result.amount_discrepancies == []
    assert result.missing == []
    assert result.ambiguous == [
        AmbiguousPayment(
            expected_payment=expected,
            reason=AMBIGUOUS_MULTIPLE_CANDIDATES,
            candidates=(first, second),
        )
    ]
    assert result.unmatched_transactions == [first, second]


def test_multiple_fallback_candidates_are_ambiguous() -> None:
    expected = _expected(1, reference=None)
    first = _transaction(10, day=10, reference=None)
    second = _transaction(11, day=11, reference=None)

    result = reconcile_payments([expected], [second, first])

    assert result.matched == []
    assert result.ambiguous == [
        AmbiguousPayment(
            expected_payment=expected,
            reason=AMBIGUOUS_MULTIPLE_CANDIDATES,
            candidates=(first, second),
        )
    ]
    assert result.unmatched_transactions == [first, second]


def test_reference_collision_marks_all_competing_expected_payments_ambiguous() -> None:
    first_expected = _expected(1)
    second_expected = _expected(2)
    transaction = _transaction(10)

    result = reconcile_payments([second_expected, first_expected], [transaction])

    assert result.matched == []
    assert result.amount_discrepancies == []
    assert result.missing == []
    assert result.ambiguous == [
        AmbiguousPayment(
            expected_payment=first_expected,
            reason=AMBIGUOUS_SHARED_TRANSACTION,
            candidates=(transaction,),
        ),
        AmbiguousPayment(
            expected_payment=second_expected,
            reason=AMBIGUOUS_SHARED_TRANSACTION,
            candidates=(transaction,),
        ),
    ]
    assert result.unmatched_transactions == [transaction]


def test_fallback_collision_marks_all_competing_expected_payments_ambiguous() -> None:
    first_expected = _expected(1, reference=None)
    second_expected = _expected(2, reference=None)
    transaction = _transaction(10, reference=None)

    result = reconcile_payments([second_expected, first_expected], [transaction])

    assert result.matched == []
    assert result.ambiguous == [
        AmbiguousPayment(
            expected_payment=first_expected,
            reason=AMBIGUOUS_SHARED_TRANSACTION,
            candidates=(transaction,),
        ),
        AmbiguousPayment(
            expected_payment=second_expected,
            reason=AMBIGUOUS_SHARED_TRANSACTION,
            candidates=(transaction,),
        ),
    ]
    assert result.unmatched_transactions == [transaction]


def test_ambiguous_reference_candidates_are_reserved_from_fallback() -> None:
    ambiguous_expected = _expected(1, reference="INV-1", amount_cents=10000)
    fallback_expected = _expected(2, reference=None, amount_cents=10000)
    first_candidate = _transaction(10, day=10, amount_cents=10000, reference="INV-1")
    second_candidate = _transaction(11, day=11, amount_cents=5000, reference="INV-1")

    result = reconcile_payments(
        [ambiguous_expected, fallback_expected],
        [first_candidate, second_candidate],
    )

    assert result.matched == []
    assert result.missing == [fallback_expected]
    assert result.ambiguous == [
        AmbiguousPayment(
            expected_payment=ambiguous_expected,
            reason=AMBIGUOUS_MULTIPLE_CANDIDATES,
            candidates=(first_candidate, second_candidate),
        )
    ]
    assert result.unmatched_transactions == [first_candidate, second_candidate]


def test_reference_match_blocks_fallback_for_same_actual() -> None:
    reference_expected = _expected(1, reference="INV-1")
    fallback_expected = _expected(2, reference=None)
    transaction = _transaction(10, reference="INV-1")

    result = reconcile_payments(
        [reference_expected, fallback_expected],
        [transaction],
    )

    assert result.matched == [
        MatchedPayment(
            expected_payment=reference_expected,
            transaction=transaction,
            match_method="reference",
        )
    ]
    assert result.missing == [fallback_expected]
    assert result.unmatched_transactions == []


def test_negative_and_zero_transactions_remain_unmatched() -> None:
    expected = _expected(1, reference="INV-1")
    negative = _transaction(10, amount_cents=-10000, reference="INV-1")
    zero = _transaction(11, amount_cents=0, reference="INV-1")

    result = reconcile_payments([expected], [zero, negative])

    assert result.matched == []
    assert result.missing == [expected]
    assert result.unmatched_transactions == [negative, zero]


def test_multiple_transactions_are_not_combined() -> None:
    expected = _expected(1, reference=None, amount_cents=10000)
    first = _transaction(10, amount_cents=6000, reference=None)
    second = _transaction(11, amount_cents=4000, reference=None)

    result = reconcile_payments([expected], [first, second])

    assert result.matched == []
    assert result.missing == [expected]
    assert result.unmatched_transactions == [first, second]


def test_one_transaction_is_not_split_across_expected_payments() -> None:
    first_expected = _expected(1, reference=None, amount_cents=4000)
    second_expected = _expected(2, reference=None, amount_cents=6000)
    transaction = _transaction(10, amount_cents=10000, reference=None)

    result = reconcile_payments([second_expected, first_expected], [transaction])

    assert result.matched == []
    assert result.missing == [first_expected, second_expected]
    assert result.unmatched_transactions == [transaction]


def test_non_positive_expected_payments_do_not_match() -> None:
    zero_expected = _expected(1, amount_cents=0)
    negative_expected = _expected(2, amount_cents=-10000)
    transaction = _transaction(10)

    result = reconcile_payments([negative_expected, zero_expected], [transaction])

    assert result.matched == []
    assert result.missing == [zero_expected, negative_expected]
    assert result.unmatched_transactions == [transaction]


def test_results_are_deterministically_ordered() -> None:
    expected_three = _expected(3, day=12, reference="C", amount_cents=30000)
    expected_one = _expected(1, day=10, reference="A", amount_cents=10000)
    expected_two = _expected(2, day=10, reference="B", amount_cents=20000)
    expected_five = _expected(5, day=11, reference="MISSING", amount_cents=50000)
    expected_four = _expected(4, day=11, reference="DUP", amount_cents=60000)

    transaction_five = _transaction(50, day=11, reference="DUP", amount_cents=60000)
    transaction_four = _transaction(40, day=10, reference="DUP", amount_cents=60000)
    transaction_three = _transaction(30, day=12, reference="C", amount_cents=30000)
    transaction_one = _transaction(10, day=10, reference="A", amount_cents=10000)
    transaction_two = _transaction(20, day=10, reference="B", amount_cents=20000)

    result = reconcile_payments(
        [expected_three, expected_five, expected_one, expected_four, expected_two],
        [transaction_five, transaction_three, transaction_one, transaction_four, transaction_two],
    )

    assert [item.expected_payment.id for item in result.matched] == [1, 2, 3]
    assert [item.transaction.id for item in result.matched] == [10, 20, 30]
    assert [item.id for item in result.missing] == [5]
    assert [item.expected_payment.id for item in result.ambiguous] == [4]
    assert [transaction.id for transaction in result.ambiguous[0].candidates] == [40, 50]
    assert [transaction.id for transaction in result.unmatched_transactions] == [40, 50]


def test_every_actual_transaction_is_accounted_for_exactly_once() -> None:
    expected_match = _expected(1, reference="A", amount_cents=10000)
    expected_discrepancy = _expected(2, reference="B", amount_cents=20000)
    expected_ambiguous = _expected(3, reference="C", amount_cents=30000)
    expected_missing = _expected(4, reference=None, amount_cents=40000)

    matched_transaction = _transaction(10, reference="A", amount_cents=10000)
    discrepancy_transaction = _transaction(20, reference="B", amount_cents=19000)
    ambiguous_first = _transaction(30, day=10, reference="C", amount_cents=30000)
    ambiguous_second = _transaction(31, day=10, reference="C", amount_cents=30000)
    negative_transaction = _transaction(40, amount_cents=-5000, reference=None)
    zero_transaction = _transaction(41, amount_cents=0, reference=None)
    unmatched_positive = _transaction(50, amount_cents=50000, reference=None)

    actual_transactions = [
        unmatched_positive,
        zero_transaction,
        ambiguous_second,
        discrepancy_transaction,
        negative_transaction,
        matched_transaction,
        ambiguous_first,
    ]

    result = reconcile_payments(
        [
            expected_missing,
            expected_ambiguous,
            expected_match,
            expected_discrepancy,
        ],
        actual_transactions,
    )

    matched_ids = [item.transaction.id for item in result.matched]
    discrepancy_ids = [item.transaction.id for item in result.amount_discrepancies]
    unmatched_ids = [transaction.id for transaction in result.unmatched_transactions]

    assert matched_ids == [10]
    assert discrepancy_ids == [20]
    assert unmatched_ids == [30, 31, 40, 41, 50]
    assert len(matched_ids) == len(set(matched_ids))
    assert len(discrepancy_ids) == len(set(discrepancy_ids))
    assert len(unmatched_ids) == len(set(unmatched_ids))
    assert set(matched_ids).isdisjoint(discrepancy_ids)
    assert set(matched_ids).isdisjoint(unmatched_ids)
    assert set(discrepancy_ids).isdisjoint(unmatched_ids)
    assert set(matched_ids) | set(discrepancy_ids) | set(unmatched_ids) == {
        transaction.id for transaction in actual_transactions
    }
    assert len(matched_ids) + len(discrepancy_ids) + len(unmatched_ids) == len(
        actual_transactions
    )
