"""Tests for the CSV transaction parsing and validation service."""

import hashlib
from datetime import date

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import ImportBatch, Transaction
from app.services.csv_importer import (
    MAX_DESCRIPTION_LENGTH,
    MAX_FILE_SIZE_BYTES,
    MAX_INT64,
    MAX_REFERENCE_LENGTH,
    MIN_INT64,
    parse_transactions_csv,
)


def _csv_bytes(text: str) -> bytes:
    return text.encode("utf-8")


def test_parse_valid_csv_with_all_supported_columns() -> None:
    """Parses valid CSV rows into exact integer minor units and SHA-256 hash."""
    raw_text = (
        "date,description,amount,currency,reference,extra_ignored\n"
        "2026-01-10,  Client invoice payment  ,125.50,usd, INV-1001 ,ignored_value\n"
        "2026-01-11,Refund,-25.00,USD,,another_ignored\n"
        "2026-01-12,Zero adjustment,0.00,USD,ADJ-0,\n"
    )
    raw_bytes = _csv_bytes(raw_text)

    result = parse_transactions_csv("january.csv", raw_bytes, content_type="text/csv")

    assert result.is_valid is True
    assert result.errors == []
    assert result.filename == "january.csv"
    assert result.file_hash == hashlib.sha256(raw_bytes).hexdigest()
    assert result.total_rows == 3
    assert result.valid_row_count == 3
    assert result.total_amount_cents == 10050

    assert result.valid_rows[0].row_number == 1
    assert result.valid_rows[0].transaction_date == date(2026, 1, 10)
    assert result.valid_rows[0].description == "Client invoice payment"
    assert result.valid_rows[0].amount_cents == 12550
    assert result.valid_rows[0].currency == "USD"
    assert result.valid_rows[0].reference == "INV-1001"

    assert result.valid_rows[1].row_number == 2
    assert result.valid_rows[1].amount_cents == -2500
    assert result.valid_rows[1].reference is None

    assert result.valid_rows[2].row_number == 3
    assert result.valid_rows[2].amount_cents == 0
    assert result.valid_rows[2].currency == "USD"
    assert result.valid_rows[2].reference == "ADJ-0"


def test_parse_valid_csv_with_transaction_date_alias_and_utf8_bom() -> None:
    """Accepts transaction_date header alias, UTF-8 BOM, and omitted optional columns."""
    raw_bytes = (
        "  Transaction_Date  , DESCRIPTION , Amount \n2026-02-01,NA,0.10\n2026-02-02,null,0.20\n"
    ).encode("utf-8-sig")

    result = parse_transactions_csv("export.CSV", raw_bytes)

    assert result.is_valid is True
    assert result.errors == []
    assert result.valid_row_count == 2
    assert result.total_amount_cents == 30
    # Verify keep_default_na=False preserved literal "NA" and "null" descriptions.
    assert [tx.description for tx in result.valid_rows] == ["NA", "null"]
    assert [tx.amount_cents for tx in result.valid_rows] == [10, 20]
    assert all(tx.currency == "USD" and tx.reference is None for tx in result.valid_rows)


def test_skips_blank_lines_without_counting_them_as_rows() -> None:
    """Blank and comma-only lines are skipped and do not skew 1-based row numbers."""
    raw_bytes = _csv_bytes(
        "date,description,amount\n"
        "\n"
        "2026-03-01,First item,10.00\n"
        "   ,   ,   \n"
        ",,\n"
        "2026-03-02,Second item,20.00\n"
        "\n"
    )

    result = parse_transactions_csv("blanks.csv", raw_bytes)

    assert result.is_valid is True
    assert result.total_rows == 2
    assert result.valid_row_count == 2
    assert [tx.row_number for tx in result.valid_rows] == [1, 2]
    assert result.total_amount_cents == 3000


def test_rejects_empty_and_whitespace_files() -> None:
    """Empty and whitespace-only files fail cleanly with file-level errors."""
    empty_result = parse_transactions_csv("empty.csv", b"")
    assert empty_result.is_valid is False
    assert empty_result.valid_rows == []
    assert empty_result.errors[0].row_number is None
    assert empty_result.errors[0].field == "file"

    ws_result = parse_transactions_csv("whitespace.csv", b"   \n\t\n")
    assert ws_result.is_valid is False
    assert ws_result.errors[0].field == "file"


def test_rejects_oversized_file() -> None:
    """Files larger than 5 MB are rejected before parsing."""
    oversized = b"a" * (MAX_FILE_SIZE_BYTES + 1)

    result = parse_transactions_csv("huge.csv", oversized)

    assert result.is_valid is False
    assert result.file_hash == hashlib.sha256(oversized).hexdigest()
    assert any(err.field == "file" and "5 MB" in err.message for err in result.errors)


def test_rejects_unsupported_extension_and_content_type() -> None:
    """Non-CSV extensions and non-CSV MIME types are rejected."""
    xlsx_result = parse_transactions_csv(
        "ledger.xlsx",
        _csv_bytes("date,description,amount\n2026-01-01,Test,10.00\n"),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )

    assert xlsx_result.is_valid is False
    assert len(xlsx_result.errors) == 2
    assert all(err.field == "file" for err in xlsx_result.errors)


def test_rejects_invalid_utf8_encoding() -> None:
    """Non-UTF-8 byte sequences return a clear encoding error."""
    invalid_bytes = b"\xff\xfe\x00\x00date,description,amount"

    result = parse_transactions_csv("bad_encoding.csv", invalid_bytes)

    assert result.is_valid is False
    assert result.errors[0].field == "file"
    assert "UTF-8" in result.errors[0].message


def test_rejects_missing_required_columns() -> None:
    """Missing required columns are all reported on headers."""
    raw_bytes = _csv_bytes("date,notes\n2026-01-01,Missing description and amount\n")

    result = parse_transactions_csv("missing_cols.csv", raw_bytes)

    assert result.is_valid is False
    assert result.total_rows == 0
    missing_msgs = [err.message for err in result.errors]
    assert any("description" in msg for msg in missing_msgs)
    assert any("amount" in msg for msg in missing_msgs)


def test_rejects_duplicate_and_conflicting_headers() -> None:
    """Duplicate headers (even differing in case) and dual date aliases are rejected."""
    dup_bytes = _csv_bytes("Date,date,description,amount\n2026-01-01,2026-01-01,Dup,5.00\n")
    dup_result = parse_transactions_csv("dup_headers.csv", dup_bytes)

    assert dup_result.is_valid is False
    assert any("Duplicate column header 'date'" in err.message for err in dup_result.errors)

    alias_bytes = _csv_bytes(
        "date,transaction_date,description,amount\n2026-01-01,2026-01-01,Both,5.00\n"
    )
    alias_result = parse_transactions_csv("both_dates.csv", alias_bytes)

    assert alias_result.is_valid is False
    assert any("both 'date' and 'transaction_date'" in err.message for err in alias_result.errors)


def test_rejects_header_only_or_all_blank_data_rows() -> None:
    """A CSV with headers and zero transaction rows is invalid."""
    raw_bytes = _csv_bytes("date,description,amount\n\n,,\n")

    result = parse_transactions_csv("header_only.csv", raw_bytes)

    assert result.is_valid is False
    assert result.total_rows == 0
    assert result.valid_row_count == 0
    assert any(err.field == "file" for err in result.errors)


def test_rejects_malformed_csv_syntax() -> None:
    """Malformed CSV quotes/columns return a clear file-level error."""
    raw_bytes = _csv_bytes('date,description,amount\n2026-01-01,"Unclosed quote,10.00\n')

    result = parse_transactions_csv("malformed.csv", raw_bytes)

    assert result.is_valid is False
    assert result.errors[0].field == "file"


@pytest.mark.parametrize(
    "bad_date",
    ["01/15/2026", "2026/01/15", "20260115", "2026-W03-1", "2026-02-30", "not-a-date", ""],
)
def test_rejects_non_iso_and_invalid_dates(bad_date: str) -> None:
    """Only strict valid ISO YYYY-MM-DD dates are accepted."""
    raw_bytes = _csv_bytes(f"date,description,amount\n{bad_date},Test,10.00\n")

    result = parse_transactions_csv("bad_date.csv", raw_bytes)

    assert result.is_valid is False
    assert len(result.errors) == 1
    assert result.errors[0].row_number == 1
    assert result.errors[0].field == "date"


@pytest.mark.parametrize(
    "bad_amount",
    ["$12.50", "1,234.50", "12.345", "12.", "1e2", "NaN", "Infinity", "-inf", "abc", ""],
)
def test_rejects_invalid_amounts_and_excess_decimals(bad_amount: str) -> None:
    """Rejects currency symbols, separators, >2 decimals, NaN/Infinity, and non-numbers."""
    raw_bytes = _csv_bytes(f'date,description,amount\n2026-01-01,Test,"{bad_amount}"\n')

    result = parse_transactions_csv("bad_amount.csv", raw_bytes)

    assert result.is_valid is False
    assert len(result.errors) == 1
    assert result.errors[0].row_number == 1
    assert result.errors[0].field == "amount"


def test_handles_precise_decimal_edge_cases_without_float_drift() -> None:
    """Amounts like 19.99, 0.10, 0.20, .50, and -0.01 convert cleanly to cents."""
    raw_bytes = _csv_bytes(
        "date,description,amount\n"
        "2026-01-01,Item A,19.99\n"
        "2026-01-02,Item B,0.10\n"
        "2026-01-03,Item C,0.20\n"
        "2026-01-04,Item D,.50\n"
        "2026-01-05,Item E,-0.01\n"
        "2026-01-06,Item F,100\n"
    )

    result = parse_transactions_csv("precision.csv", raw_bytes)

    assert result.is_valid is True
    assert [tx.amount_cents for tx in result.valid_rows] == [1999, 10, 20, 50, -1, 10000]
    assert result.total_amount_cents == 12078


def test_collects_all_row_errors_and_preserves_valid_rows() -> None:
    """Validates every row instead of stopping early, keeping valid rows with is_valid=False."""
    long_desc = "x" * (MAX_DESCRIPTION_LENGTH + 1)
    long_ref = "r" * (MAX_REFERENCE_LENGTH + 1)
    raw_bytes = _csv_bytes(
        "date,description,amount,currency,reference\n"
        "2026-01-01,Valid row 1,25.00,USD,REF-1\n"
        "01/02/2026,,12.345,US,\n"
        "2026-01-03,Valid row 2,15.50,USD,REF-2\n"
        f"2026-01-04,{long_desc},10.00,USD,{long_ref}\n"
    )

    result = parse_transactions_csv("mixed_errors.csv", raw_bytes)

    assert result.is_valid is False
    assert result.total_rows == 4
    assert result.valid_row_count == 2
    assert [tx.row_number for tx in result.valid_rows] == [1, 3]
    assert result.total_amount_cents == 4050

    row_2_fields = {err.field for err in result.errors if err.row_number == 2}
    row_4_fields = {err.field for err in result.errors if err.row_number == 4}
    assert row_2_fields == {"date", "description", "amount", "currency"}
    assert row_4_fields == {"description", "reference"}


def test_rejects_mixed_currencies_within_single_file() -> None:
    """Rejects files with more than one distinct valid currency."""
    raw_bytes = _csv_bytes(
        "date,description,amount,currency\n"
        "2026-01-01,US payment,100.00,USD\n"
        "2026-01-02,Bangladesh payment,8000.00,BDT\n"
    )

    result = parse_transactions_csv("mixed_currency.csv", raw_bytes)

    assert result.is_valid is False
    assert result.valid_row_count == 2
    assert result.total_amount_cents == 0
    assert len(result.errors) == 1
    assert result.errors[0].row_number is None
    assert result.errors[0].field == "currency"
    assert "BDT, USD" in result.errors[0].message


def test_does_not_create_or_touch_database(db_session: Session) -> None:
    """Parsing a CSV never writes to the configured SQLite database."""
    raw_bytes = _csv_bytes("date,description,amount\n2026-01-01,Check,10.00\n")

    result = parse_transactions_csv("no_db.csv", raw_bytes)

    assert result.is_valid is True
    assert db_session.execute(select(func.count()).select_from(ImportBatch)).scalar_one() == 0
    assert db_session.execute(select(func.count()).select_from(Transaction)).scalar_one() == 0


def test_rejects_row_with_extra_field_instead_of_shifting_columns() -> None:
    """A row with an extra field is rejected instead of silently dropping data."""
    raw_bytes = _csv_bytes("date,description,amount,currency\nDROPPED,2026-01-01,Coffee,3.50,USD\n")

    result = parse_transactions_csv("extra_field.csv", raw_bytes)

    assert result.is_valid is False
    assert result.total_rows == 1
    assert result.valid_row_count == 0
    assert result.valid_rows == []
    assert len(result.errors) == 1
    assert result.errors[0].row_number == 1
    assert result.errors[0].field == "row"
    assert "5 fields" in result.errors[0].message
    assert "4" in result.errors[0].message


def test_rejects_row_with_missing_field_even_when_trailing_column_is_optional() -> None:
    """A short row is rejected rather than padded, even for an optional column."""
    raw_bytes = _csv_bytes("date,description,amount,currency\n2026-01-01,Coffee,3.50\n")

    result = parse_transactions_csv("missing_field.csv", raw_bytes)

    assert result.is_valid is False
    assert result.valid_row_count == 0
    assert len(result.errors) == 1
    assert result.errors[0].row_number == 1
    assert result.errors[0].field == "row"
    assert "3 fields" in result.errors[0].message
    assert "4" in result.errors[0].message


def test_rejects_bad_width_row_and_preserves_other_valid_rows_for_preview() -> None:
    """Row-width errors do not discard valid rows or misnumber later rows."""
    raw_bytes = _csv_bytes(
        "date,description,amount\n"
        "2026-01-01,Valid one,10.00\n"
        "2026-01-02,Bad width,20.00,extra\n"
        "2026-01-03,Valid two,30.00\n"
    )

    result = parse_transactions_csv("mixed_widths.csv", raw_bytes)

    assert result.is_valid is False
    assert result.total_rows == 3
    assert result.valid_row_count == 2
    assert [tx.row_number for tx in result.valid_rows] == [1, 3]
    assert result.valid_rows[0].description == "Valid one"
    assert result.valid_rows[1].description == "Valid two"
    assert result.total_amount_cents == 4000
    assert len(result.errors) == 1
    assert result.errors[0].row_number == 2
    assert result.errors[0].field == "row"


def test_preserves_quoted_commas_and_multiline_descriptions() -> None:
    """Quoted commas and quoted newlines stay inside one field and one record."""
    raw_bytes = _csv_bytes(
        "date,description,amount,currency\n"
        '2026-01-01,"Coffee, pastry",3.50,USD\n'
        '2026-01-02,"Line one\nLine two",4.00,USD\n'
    )

    result = parse_transactions_csv("quoted_fields.csv", raw_bytes)

    assert result.is_valid is True
    assert result.total_rows == 2
    assert [tx.row_number for tx in result.valid_rows] == [1, 2]
    assert [tx.description for tx in result.valid_rows] == [
        "Coffee, pastry",
        "Line one\nLine two",
    ]
    assert result.total_amount_cents == 750


def test_accepts_bdt_currency() -> None:
    """BDT is a supported two-decimal currency."""
    raw_bytes = _csv_bytes("date,description,amount,currency\n2026-01-01,Local sale,1250.75,BDT\n")

    result = parse_transactions_csv("bdt.csv", raw_bytes)

    assert result.is_valid is True
    assert result.valid_rows[0].currency == "BDT"
    assert result.valid_rows[0].amount_cents == 125075
    assert result.total_amount_cents == 125075


@pytest.mark.parametrize("bad_currency", ["EUR", "JPY", "NAN", "GBP"])
def test_rejects_unsupported_currencies(bad_currency: str) -> None:
    """Only USD and BDT are accepted for the MVP."""
    raw_bytes = _csv_bytes(
        f"date,description,amount,currency\n2026-01-01,Unsupported,10.00,{bad_currency}\n"
    )

    result = parse_transactions_csv("unsupported_currency.csv", raw_bytes)

    assert result.is_valid is False
    assert result.valid_row_count == 0
    assert len(result.errors) == 1
    assert result.errors[0].row_number == 1
    assert result.errors[0].field == "currency"
    assert f"Unsupported currency '{bad_currency}'" in result.errors[0].message
    assert "BDT, USD" in result.errors[0].message


def test_rejects_blank_currency_cell_when_currency_column_is_present() -> None:
    """A blank currency cell is an error instead of silently defaulting to USD."""
    raw_bytes = _csv_bytes("date,description,amount,currency\n2026-01-01,Coffee,3.50,\n")

    result = parse_transactions_csv("blank_currency.csv", raw_bytes)

    assert result.is_valid is False
    assert result.valid_row_count == 0
    assert len(result.errors) == 1
    assert result.errors[0].row_number == 1
    assert result.errors[0].field == "currency"
    assert "Currency is required" in result.errors[0].message


def test_defaults_to_usd_when_currency_column_is_absent() -> None:
    """Omitting the currency column entirely keeps the approved USD default."""
    raw_bytes = _csv_bytes("date,description,amount\n2026-01-01,Coffee,3.50\n")

    result = parse_transactions_csv("no_currency_column.csv", raw_bytes)

    assert result.is_valid is True
    assert result.valid_rows[0].currency == "USD"


def test_accepts_amounts_at_signed_64_bit_limits() -> None:
    """Amounts exactly at the signed 64-bit cents boundaries are accepted."""
    raw_bytes = _csv_bytes(
        "date,description,amount,currency\n"
        "2026-01-01,Max amount,92233720368547758.07,USD\n"
        "2026-01-02,Min amount,-92233720368547758.08,USD\n"
    )

    result = parse_transactions_csv("limit_amounts.csv", raw_bytes)

    assert result.is_valid is True
    assert [tx.amount_cents for tx in result.valid_rows] == [MAX_INT64, MIN_INT64]
    assert result.total_amount_cents == -1


@pytest.mark.parametrize("bad_amount", ["92233720368547758.08", "-92233720368547758.09"])
def test_rejects_amounts_outside_signed_64_bit_range(bad_amount: str) -> None:
    """Amounts just beyond the signed 64-bit cents range produce a clear error."""
    raw_bytes = _csv_bytes(
        f"date,description,amount,currency\n2026-01-01,Too large,{bad_amount},USD\n"
    )

    result = parse_transactions_csv("out_of_range_amount.csv", raw_bytes)

    assert result.is_valid is False
    assert result.valid_row_count == 0
    assert len(result.errors) == 1
    assert result.errors[0].row_number == 1
    assert result.errors[0].field == "amount"
    assert "64-bit" in result.errors[0].message


@pytest.mark.parametrize("amount", ["92233720368547758.07", "-92233720368547758.08"])
def test_rejects_aggregate_total_outside_signed_64_bit_range(amount: str) -> None:
    """Individually valid rows whose sum overflows int64 fail with a file error."""
    raw_bytes = _csv_bytes(
        "date,description,amount,currency\n"
        f"2026-01-01,First,{amount},USD\n"
        f"2026-01-02,Second,{amount},USD\n"
    )

    result = parse_transactions_csv("total_overflow.csv", raw_bytes)

    assert result.is_valid is False
    assert result.total_rows == 2
    assert result.valid_row_count == 2
    assert result.total_amount_cents == 0
    assert len(result.errors) == 1
    assert result.errors[0].row_number is None
    assert result.errors[0].field == "total_amount_cents"
    assert "64-bit" in result.errors[0].message
