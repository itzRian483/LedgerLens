"""Validation and CSV parsing for expected incoming payments."""

import csv
import io
import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date

from app.services.csv_importer import (
    DEFAULT_CURRENCY,
    MAX_DESCRIPTION_LENGTH,
    MAX_FILE_SIZE_BYTES,
    MAX_INT64,
    MAX_REFERENCE_LENGTH,
    SUPPORTED_CURRENCIES,
)

REQUIRED_COLUMNS = ("expected_date", "description", "amount")
OPTIONAL_COLUMNS = ("currency", "reference")

_ISO_DATE_PATTERN = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
_AMOUNT_PATTERN = re.compile(r"^[+-]?(?:[0-9]+|[0-9]*\.[0-9]+)$")
_CURRENCY_PATTERN = re.compile(r"^[A-Z]{3}$")


@dataclass(frozen=True, slots=True)
class ExpectedPaymentValues:
    """Validated expected-payment fields ready for persistence."""

    expected_date: date
    description: str
    amount_cents: int
    currency: str
    reference: str | None


@dataclass(frozen=True, slots=True)
class ExpectedPaymentValidationError:
    """A field- or row-level expected-payment validation error."""

    row_number: int | None
    field: str | None
    message: str


@dataclass(frozen=True, slots=True)
class ExpectedPaymentCsvResult:
    """Validation outcome for an uploaded expected-payment CSV file."""

    filename: str
    valid_rows: list[ExpectedPaymentValues]
    errors: list[ExpectedPaymentValidationError]
    total_rows: int
    valid_row_count: int
    is_valid: bool


def _failure_result(
    filename: str,
    errors: list[ExpectedPaymentValidationError],
) -> ExpectedPaymentCsvResult:
    return ExpectedPaymentCsvResult(
        filename=filename,
        valid_rows=[],
        errors=errors,
        total_rows=0,
        valid_row_count=0,
        is_valid=False,
    )


def parse_amount_cents(raw_value: str) -> tuple[int | None, str | None]:
    """Convert a plain decimal string into positive integer cents without floats."""
    cleaned = raw_value.strip()
    if not cleaned:
        return None, "Amount is required."
    if not _AMOUNT_PATTERN.match(cleaned):
        return None, (
            "Amount must be a plain decimal number without currency symbols or separators."
        )

    sign = 1
    unsigned = cleaned
    if unsigned[0] in "+-":
        if unsigned[0] == "-":
            sign = -1
        unsigned = unsigned[1:]

    whole_part, dot, fraction_part = unsigned.partition(".")
    if dot and len(fraction_part) > 2:
        return None, "Amount cannot have more than two decimal places."

    whole_digits = whole_part.lstrip("0") or "0"
    if len(whole_digits) > 19:
        return None, "Amount is outside the supported 64-bit integer range."

    whole_value = int(whole_digits)
    fraction_digits = fraction_part.ljust(2, "0") if fraction_part else "00"
    cents = whole_value * 100 + int(fraction_digits)
    if sign < 0:
        cents = -cents

    if cents <= 0:
        return None, "Amount must be greater than zero."
    if cents > MAX_INT64:
        return None, "Amount is outside the supported 64-bit integer range."
    return cents, None


def _parse_iso_date(raw_value: str) -> tuple[date | None, str | None]:
    cleaned = raw_value.strip()
    if not cleaned:
        return None, "Expected date is required."
    if not _ISO_DATE_PATTERN.match(cleaned):
        return None, "Expected date must be in ISO YYYY-MM-DD format."
    try:
        return date.fromisoformat(cleaned), None
    except ValueError:
        return None, f"Invalid calendar date '{cleaned}'."


def _validate_fields(
    row_number: int | None,
    expected_date: date | None,
    description_raw: str,
    amount_raw: str,
    currency_raw: str,
    reference_raw: str | None,
) -> tuple[ExpectedPaymentValues | None, list[ExpectedPaymentValidationError]]:
    errors: list[ExpectedPaymentValidationError] = []

    description = description_raw.strip()
    if not description:
        errors.append(
            ExpectedPaymentValidationError(
                row_number=row_number,
                field="description",
                message="Description is required.",
            )
        )
    elif len(description) > MAX_DESCRIPTION_LENGTH:
        errors.append(
            ExpectedPaymentValidationError(
                row_number=row_number,
                field="description",
                message=f"Description exceeds maximum length of {MAX_DESCRIPTION_LENGTH}.",
            )
        )

    amount_cents, amount_error = parse_amount_cents(amount_raw)
    if amount_error:
        errors.append(
            ExpectedPaymentValidationError(
                row_number=row_number,
                field="amount",
                message=amount_error,
            )
        )

    currency = currency_raw.strip().upper()
    if not currency:
        errors.append(
            ExpectedPaymentValidationError(
                row_number=row_number,
                field="currency",
                message="Currency is required.",
            )
        )
    elif not _CURRENCY_PATTERN.match(currency):
        errors.append(
            ExpectedPaymentValidationError(
                row_number=row_number,
                field="currency",
                message="Currency must be a 3-letter ISO code (for example, USD).",
            )
        )
    elif currency not in SUPPORTED_CURRENCIES:
        supported = ", ".join(sorted(SUPPORTED_CURRENCIES))
        errors.append(
            ExpectedPaymentValidationError(
                row_number=row_number,
                field="currency",
                message=f"Unsupported currency '{currency}'. Supported currencies: {supported}.",
            )
        )

    reference: str | None = None
    if reference_raw is not None:
        cleaned_reference = reference_raw.strip()
        if cleaned_reference:
            reference = cleaned_reference
            if len(reference) > MAX_REFERENCE_LENGTH:
                errors.append(
                    ExpectedPaymentValidationError(
                        row_number=row_number,
                        field="reference",
                        message=f"Reference exceeds maximum length of {MAX_REFERENCE_LENGTH}.",
                    )
                )

    if (
        errors
        or expected_date is None
        or amount_cents is None
        or not description
        or not currency
    ):
        return None, errors

    return (
        ExpectedPaymentValues(
            expected_date=expected_date,
            description=description,
            amount_cents=amount_cents,
            currency=currency,
            reference=reference,
        ),
        [],
    )


def validate_expected_payment(
    *,
    expected_date: date,
    description: str,
    amount: str,
    currency: str,
    reference: str | None,
) -> tuple[ExpectedPaymentValues | None, list[ExpectedPaymentValidationError]]:
    """Validate manual expected-payment input using the shared field rules."""
    return _validate_fields(
        row_number=None,
        expected_date=expected_date,
        description_raw=description,
        amount_raw=amount,
        currency_raw=currency,
        reference_raw=reference,
    )


def _validate_file_metadata(filename: str, content: bytes) -> list[ExpectedPaymentValidationError]:
    errors: list[ExpectedPaymentValidationError] = []
    if not filename.strip().lower().endswith(".csv"):
        errors.append(
            ExpectedPaymentValidationError(
                row_number=None,
                field="file",
                message="Unsupported file format. Only .csv files are allowed.",
            )
        )

    if len(content) == 0:
        errors.append(
            ExpectedPaymentValidationError(
                row_number=None,
                field="file",
                message="Uploaded file is empty.",
            )
        )
    elif len(content) > MAX_FILE_SIZE_BYTES:
        errors.append(
            ExpectedPaymentValidationError(
                row_number=None,
                field="file",
                message="File exceeds the maximum allowed size of 5 MB.",
            )
        )
    return errors


def _decode_utf8(content: bytes) -> tuple[str | None, list[ExpectedPaymentValidationError]]:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None, [
            ExpectedPaymentValidationError(
                row_number=None,
                field="file",
                message="File must be valid UTF-8 encoded text.",
            )
        ]

    if not text.strip():
        return None, [
            ExpectedPaymentValidationError(
                row_number=None,
                field="file",
                message="Uploaded file is empty.",
            )
        ]
    return text, []


def _iter_csv_records(text: str) -> Iterator[list[str]]:
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    yield from reader


def _validate_headers(
    raw_headers: list[str] | None,
) -> tuple[dict[str, int] | None, int, list[ExpectedPaymentValidationError]]:
    if raw_headers is None:
        return (
            None,
            0,
            [
                ExpectedPaymentValidationError(
                    row_number=None,
                    field="headers",
                    message="CSV file is missing a header row.",
                )
            ],
        )

    errors: list[ExpectedPaymentValidationError] = []
    seen_headers: set[str] = set()
    column_indices: dict[str, int] = {}

    for idx, raw_name in enumerate(raw_headers):
        normalized = raw_name.strip().lower()
        if not normalized:
            errors.append(
                ExpectedPaymentValidationError(
                    row_number=None,
                    field="headers",
                    message=f"Column {idx + 1} has an empty header name.",
                )
            )
            continue

        if normalized in seen_headers:
            errors.append(
                ExpectedPaymentValidationError(
                    row_number=None,
                    field="headers",
                    message=f"Duplicate column header '{normalized}'.",
                )
            )
            continue

        seen_headers.add(normalized)
        if normalized in REQUIRED_COLUMNS or normalized in OPTIONAL_COLUMNS:
            column_indices[normalized] = idx

    for required in REQUIRED_COLUMNS:
        if required not in column_indices:
            errors.append(
                ExpectedPaymentValidationError(
                    row_number=None,
                    field="headers",
                    message=f"Missing required column: '{required}'.",
                )
            )

    if errors:
        return None, len(raw_headers), errors
    return column_indices, len(raw_headers), []


def parse_expected_payments_csv(
    filename: str,
    content: bytes,
) -> ExpectedPaymentCsvResult:
    """Validate an entire expected-payment CSV before any database writes."""
    metadata_errors = _validate_file_metadata(filename, content)
    if metadata_errors:
        return _failure_result(filename, metadata_errors)

    text, encoding_errors = _decode_utf8(content)
    if encoding_errors or text is None:
        return _failure_result(filename, encoding_errors)

    try:
        records = _iter_csv_records(text)
        raw_headers = next((record for record in records if record), None)
    except csv.Error as exc:
        return _failure_result(
            filename,
            [
                ExpectedPaymentValidationError(
                    row_number=None,
                    field="file",
                    message=f"Malformed CSV header: {exc}",
                )
            ],
        )

    column_indices, header_count, header_errors = _validate_headers(raw_headers)
    if header_errors or column_indices is None:
        return _failure_result(filename, header_errors)

    def cell(values: list[str], column: str) -> str:
        idx = column_indices.get(column)
        if idx is None or idx >= len(values):
            return ""
        return str(values[idx])

    valid_rows: list[ExpectedPaymentValues] = []
    errors: list[ExpectedPaymentValidationError] = []
    data_row_number = 0

    try:
        for record in records:
            if not record or all(not value.strip() for value in record):
                continue

            data_row_number += 1
            if len(record) != header_count:
                errors.append(
                    ExpectedPaymentValidationError(
                        row_number=data_row_number,
                        field="row",
                        message=(
                            f"Row has {len(record)} fields but the header has {header_count}."
                        ),
                    )
                )
                continue

            parsed_date, date_error = _parse_iso_date(cell(record, "expected_date"))
            row_errors: list[ExpectedPaymentValidationError] = []
            if date_error:
                row_errors.append(
                    ExpectedPaymentValidationError(
                        row_number=data_row_number,
                        field="expected_date",
                        message=date_error,
                    )
                )

            currency_raw = (
                cell(record, "currency")
                if "currency" in column_indices
                else DEFAULT_CURRENCY
            )
            values, field_errors = _validate_fields(
                row_number=data_row_number,
                expected_date=parsed_date,
                description_raw=cell(record, "description"),
                amount_raw=cell(record, "amount"),
                currency_raw=currency_raw,
                reference_raw=cell(record, "reference"),
            )
            row_errors.extend(field_errors)
            errors.extend(row_errors)
            if values is not None and not row_errors:
                valid_rows.append(values)
    except csv.Error as exc:
        return _failure_result(
            filename,
            [
                ExpectedPaymentValidationError(
                    row_number=None,
                    field="file",
                    message=f"Malformed CSV file: {exc}",
                )
            ],
        )

    if data_row_number == 0:
        errors.append(
            ExpectedPaymentValidationError(
                row_number=None,
                field="file",
                message="CSV file contains no expected payment rows.",
            )
        )

    return ExpectedPaymentCsvResult(
        filename=filename,
        valid_rows=valid_rows,
        errors=errors,
        total_rows=data_row_number,
        valid_row_count=len(valid_rows),
        is_valid=len(errors) == 0 and len(valid_rows) > 0,
    )
