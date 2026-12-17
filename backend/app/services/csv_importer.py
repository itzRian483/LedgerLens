"""CSV parsing and validation service for transaction imports."""

import csv
import hashlib
import io
import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation

MAX_FILE_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB
MAX_DESCRIPTION_LENGTH = 500
MAX_REFERENCE_LENGTH = 255

SUPPORTED_CURRENCIES = frozenset({"USD", "BDT"})
DEFAULT_CURRENCY = "USD"

MIN_INT64 = -(2**63)
MAX_INT64 = (2**63) - 1

ALLOWED_CONTENT_TYPES = frozenset(
    {
        "text/csv",
        "application/csv",
        "application/vnd.ms-excel",
        "text/plain",
        "application/octet-stream",
    }
)

DATE_COLUMN_ALIASES = frozenset({"date", "transaction_date"})
REQUIRED_COLUMNS = ("date", "description", "amount")
OPTIONAL_COLUMNS = ("currency", "reference")

_ISO_DATE_PATTERN = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
_AMOUNT_PATTERN = re.compile(r"^[+-]?(?:[0-9]+|[0-9]*\.[0-9]+)$")
_CURRENCY_PATTERN = re.compile(r"^[A-Z]{3}$")


@dataclass(frozen=True, slots=True)
class ParsedTransaction:
    """Validated transaction row ready for preview or persistence."""

    row_number: int
    transaction_date: date
    description: str
    amount_cents: int
    currency: str
    reference: str | None


@dataclass(frozen=True, slots=True)
class CsvValidationError:
    """Structured file-, header-, or row-level validation error."""

    row_number: int | None
    field: str | None
    message: str


@dataclass(frozen=True, slots=True)
class CsvParseResult:
    """Result of parsing and validating an uploaded CSV file.

    When ``is_valid`` is False, ``valid_rows`` is preview-only and must not be
    persisted. Persistence must reject invalid results and insert the import
    batch and all of its transactions in a single database transaction.
    """

    filename: str
    file_hash: str
    valid_rows: list[ParsedTransaction]
    errors: list[CsvValidationError]
    total_rows: int
    valid_row_count: int
    total_amount_cents: int
    is_valid: bool


def _failure_result(
    filename: str,
    file_hash: str,
    errors: list[CsvValidationError],
) -> CsvParseResult:
    return CsvParseResult(
        filename=filename,
        file_hash=file_hash,
        valid_rows=[],
        errors=errors,
        total_rows=0,
        valid_row_count=0,
        total_amount_cents=0,
        is_valid=False,
    )


def _validate_file_metadata(
    filename: str,
    content: bytes,
    content_type: str | None,
) -> list[CsvValidationError]:
    errors: list[CsvValidationError] = []
    cleaned_name = filename.strip().lower()
    if not cleaned_name.endswith(".csv"):
        errors.append(
            CsvValidationError(
                row_number=None,
                field="file",
                message="Unsupported file format. Only .csv files are allowed.",
            )
        )

    if content_type is not None:
        normalized_type = content_type.split(";", 1)[0].strip().lower()
        if normalized_type and normalized_type not in ALLOWED_CONTENT_TYPES:
            errors.append(
                CsvValidationError(
                    row_number=None,
                    field="file",
                    message=f"Unsupported content type '{normalized_type}'. Expected CSV.",
                )
            )

    if len(content) == 0:
        errors.append(
            CsvValidationError(
                row_number=None,
                field="file",
                message="Uploaded file is empty.",
            )
        )
    elif len(content) > MAX_FILE_SIZE_BYTES:
        errors.append(
            CsvValidationError(
                row_number=None,
                field="file",
                message="File exceeds the maximum allowed size of 5 MB.",
            )
        )

    return errors


def _decode_utf8(content: bytes) -> tuple[str | None, list[CsvValidationError]]:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None, [
            CsvValidationError(
                row_number=None,
                field="file",
                message="File must be valid UTF-8 encoded text.",
            )
        ]

    if not text.strip():
        return None, [
            CsvValidationError(
                row_number=None,
                field="file",
                message="Uploaded file is empty.",
            )
        ]

    return text, []


def _iter_csv_records(text: str) -> Iterator[list[str]]:
    """Yield CSV records while preserving quoted commas and multiline fields."""
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    yield from reader


def _validate_headers(
    raw_headers: list[str] | None,
) -> tuple[dict[str, int] | None, int, list[CsvValidationError]]:
    if raw_headers is None:
        return (
            None,
            0,
            [
                CsvValidationError(
                    row_number=None,
                    field="headers",
                    message="CSV file is missing a header row.",
                )
            ],
        )

    errors: list[CsvValidationError] = []
    seen_headers: set[str] = set()
    column_indices: dict[str, int] = {}
    date_aliases_seen: list[str] = []

    for idx, raw_name in enumerate(raw_headers):
        normalized = raw_name.strip().lower()
        if not normalized:
            errors.append(
                CsvValidationError(
                    row_number=None,
                    field="headers",
                    message=f"Column {idx + 1} has an empty header name.",
                )
            )
            continue

        if normalized in seen_headers:
            errors.append(
                CsvValidationError(
                    row_number=None,
                    field="headers",
                    message=f"Duplicate column header '{normalized}'.",
                )
            )
            continue

        seen_headers.add(normalized)

        if normalized in DATE_COLUMN_ALIASES:
            date_aliases_seen.append(normalized)
            column_indices.setdefault("date", idx)
        elif normalized in REQUIRED_COLUMNS or normalized in OPTIONAL_COLUMNS:
            column_indices[normalized] = idx

    if len(date_aliases_seen) > 1:
        errors.append(
            CsvValidationError(
                row_number=None,
                field="headers",
                message="CSV cannot contain both 'date' and 'transaction_date' columns.",
            )
        )

    for required in REQUIRED_COLUMNS:
        if required not in column_indices:
            label = "'date' or 'transaction_date'" if required == "date" else f"'{required}'"
            errors.append(
                CsvValidationError(
                    row_number=None,
                    field="headers",
                    message=f"Missing required column: {label}.",
                )
            )

    if errors:
        return None, len(raw_headers), errors

    return column_indices, len(raw_headers), []


def _parse_iso_date(raw_value: str) -> tuple[date | None, str | None]:
    cleaned = raw_value.strip()
    if not cleaned:
        return None, "Date is required."
    if not _ISO_DATE_PATTERN.match(cleaned):
        return None, "Date must be in ISO YYYY-MM-DD format."
    try:
        return date.fromisoformat(cleaned), None
    except ValueError:
        return None, f"Invalid calendar date '{cleaned}'."


def _parse_amount_cents(raw_value: str) -> tuple[int | None, str | None]:
    cleaned = raw_value.strip()
    if not cleaned:
        return None, "Amount is required."
    if not _AMOUNT_PATTERN.match(cleaned):
        return None, (
            "Amount must be a plain decimal number without currency symbols or separators."
        )
    try:
        amount = Decimal(cleaned)
    except InvalidOperation:
        return None, f"Invalid decimal amount '{cleaned}'."

    if not amount.is_finite():
        return None, "Amount must be a finite number."

    exponent = amount.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -2:
        return None, "Amount cannot have more than two decimal places."

    cents = int((amount * 100).to_integral_exact())
    if cents < MIN_INT64 or cents > MAX_INT64:
        return None, "Amount is outside the supported 64-bit integer range."
    return cents, None


def _parse_currency(
    raw_value: str,
    currency_column_present: bool,
) -> tuple[str | None, str | None]:
    if not currency_column_present:
        return DEFAULT_CURRENCY, None

    cleaned = raw_value.strip().upper()
    if not cleaned:
        return None, "Currency is required when the currency column is present."
    if not _CURRENCY_PATTERN.match(cleaned):
        return None, "Currency must be a 3-letter ISO code (for example, USD)."
    if cleaned not in SUPPORTED_CURRENCIES:
        supported = ", ".join(sorted(SUPPORTED_CURRENCIES))
        return None, f"Unsupported currency '{cleaned}'. Supported currencies: {supported}."
    return cleaned, None


def _validate_row(
    row_number: int,
    values: list[str],
    column_indices: dict[str, int],
) -> tuple[ParsedTransaction | None, list[CsvValidationError]]:
    row_errors: list[CsvValidationError] = []

    def cell(col: str) -> str:
        idx = column_indices.get(col)
        if idx is None or idx >= len(values):
            return ""
        return str(values[idx])

    parsed_date, date_err = _parse_iso_date(cell("date"))
    if date_err:
        row_errors.append(CsvValidationError(row_number=row_number, field="date", message=date_err))

    description = cell("description").strip()
    if not description:
        row_errors.append(
            CsvValidationError(
                row_number=row_number,
                field="description",
                message="Description is required.",
            )
        )
    elif len(description) > MAX_DESCRIPTION_LENGTH:
        row_errors.append(
            CsvValidationError(
                row_number=row_number,
                field="description",
                message=f"Description exceeds maximum length of {MAX_DESCRIPTION_LENGTH}.",
            )
        )

    amount_cents, amount_err = _parse_amount_cents(cell("amount"))
    if amount_err:
        row_errors.append(
            CsvValidationError(row_number=row_number, field="amount", message=amount_err)
        )

    currency, currency_err = _parse_currency(
        cell("currency"),
        currency_column_present="currency" in column_indices,
    )
    if currency_err:
        row_errors.append(
            CsvValidationError(row_number=row_number, field="currency", message=currency_err)
        )

    raw_reference = cell("reference").strip()
    reference: str | None = raw_reference or None
    if reference is not None and len(reference) > MAX_REFERENCE_LENGTH:
        row_errors.append(
            CsvValidationError(
                row_number=row_number,
                field="reference",
                message=f"Reference exceeds maximum length of {MAX_REFERENCE_LENGTH}.",
            )
        )

    if row_errors or parsed_date is None or amount_cents is None or currency is None:
        return None, row_errors

    return (
        ParsedTransaction(
            row_number=row_number,
            transaction_date=parsed_date,
            description=description,
            amount_cents=amount_cents,
            currency=currency,
            reference=reference,
        ),
        [],
    )


def parse_transactions_csv(
    filename: str,
    content: bytes,
    content_type: str | None = None,
) -> CsvParseResult:
    """Parse and validate a CSV transaction file without touching the database.

    Valid rows are preserved for preview even when errors exist. Callers must
    only persist a result when ``is_valid`` is True, and must write the import
    batch and all of its transactions in a single database transaction.
    """
    file_hash = hashlib.sha256(content).hexdigest()

    metadata_errors = _validate_file_metadata(filename, content, content_type)
    if metadata_errors:
        return _failure_result(filename, file_hash, metadata_errors)

    text, encoding_errors = _decode_utf8(content)
    if encoding_errors or text is None:
        return _failure_result(filename, file_hash, encoding_errors)

    try:
        records = _iter_csv_records(text)
        raw_headers = next((record for record in records if record), None)
    except csv.Error as exc:
        return _failure_result(
            filename,
            file_hash,
            [
                CsvValidationError(
                    row_number=None,
                    field="file",
                    message=f"Malformed CSV header: {exc}",
                )
            ],
        )

    column_indices, header_count, header_errors = _validate_headers(raw_headers)
    if header_errors or column_indices is None:
        return _failure_result(filename, file_hash, header_errors)

    valid_rows: list[ParsedTransaction] = []
    errors: list[CsvValidationError] = []
    currencies_seen: set[str] = set()
    data_row_number = 0

    try:
        for record in records:
            if not record or all(cell.strip() == "" for cell in record):
                continue

            data_row_number += 1
            if len(record) != header_count:
                errors.append(
                    CsvValidationError(
                        row_number=data_row_number,
                        field="row",
                        message=(
                            f"Row has {len(record)} fields but the header has {header_count}."
                        ),
                    )
                )
                continue

            parsed_tx, row_errors = _validate_row(data_row_number, record, column_indices)
            errors.extend(row_errors)
            if parsed_tx is not None:
                valid_rows.append(parsed_tx)
                currencies_seen.add(parsed_tx.currency)
    except csv.Error as exc:
        return _failure_result(
            filename,
            file_hash,
            [
                CsvValidationError(
                    row_number=None,
                    field="file",
                    message=f"Malformed CSV file: {exc}",
                )
            ],
        )

    if data_row_number == 0:
        errors.append(
            CsvValidationError(
                row_number=None,
                field="file",
                message="CSV file contains no transaction rows.",
            )
        )

    if len(currencies_seen) > 1:
        found = ", ".join(sorted(currencies_seen))
        errors.append(
            CsvValidationError(
                row_number=None,
                field="currency",
                message=(
                    f"Mixed currencies are not allowed in a single CSV import (found: {found})."
                ),
            )
        )
        total_amount_cents = 0
    else:
        total_amount_cents = sum(tx.amount_cents for tx in valid_rows)
        if total_amount_cents < MIN_INT64 or total_amount_cents > MAX_INT64:
            errors.append(
                CsvValidationError(
                    row_number=None,
                    field="total_amount_cents",
                    message="Total amount is outside the supported 64-bit integer range.",
                )
            )
            total_amount_cents = 0

    is_valid = len(errors) == 0 and len(valid_rows) > 0

    return CsvParseResult(
        filename=filename,
        file_hash=file_hash,
        valid_rows=valid_rows,
        errors=errors,
        total_rows=data_row_number,
        valid_row_count=len(valid_rows),
        total_amount_cents=total_amount_cents,
        is_valid=is_valid,
    )
