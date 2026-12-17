"""Request and response schemas for CSV import endpoints."""

from datetime import date, datetime

from pydantic import BaseModel


class ParsedRowResponse(BaseModel):
    """A validated transaction row ready for preview or import."""

    row_number: int
    transaction_date: date
    description: str
    amount_cents: int
    currency: str
    reference: str | None


class ValidationErrorResponse(BaseModel):
    """A file-, header-, or row-level CSV validation error."""

    row_number: int | None
    field: str | None
    message: str


class CsvPreviewResponse(BaseModel):
    """Validation results for an uploaded CSV file."""

    filename: str
    file_hash: str
    is_valid: bool
    total_rows: int
    valid_row_count: int
    total_amount_cents: int
    currency: str | None
    valid_rows: list[ParsedRowResponse]
    errors: list[ValidationErrorResponse]


class ImportBatchResponse(BaseModel):
    """Summary of a persisted import batch."""

    id: int
    filename: str
    file_hash: str
    source: str
    row_count: int
    total_amount_cents: int
    currency: str | None
    created_at: datetime


class ImportSummaryResponse(BaseModel):
    """Summary of the transactions saved in an import batch."""

    transaction_count: int
    total_amount_cents: int
    currency: str | None


class ImportConfirmResponse(BaseModel):
    """Response returned after an import is saved successfully."""

    batch: ImportBatchResponse
    summary: ImportSummaryResponse
