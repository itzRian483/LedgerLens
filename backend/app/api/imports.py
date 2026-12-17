"""CSV import API endpoints."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import ImportBatch, Transaction
from app.schemas.imports import (
    CsvPreviewResponse,
    ImportBatchResponse,
    ImportConfirmResponse,
    ImportSummaryResponse,
    ParsedRowResponse,
    ValidationErrorResponse,
)
from app.services.csv_importer import CsvParseResult, ParsedTransaction, parse_transactions_csv

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/imports", tags=["imports"])


def _read_upload(file: UploadFile) -> tuple[str, bytes, str | None]:
    """Read an uploaded file as bytes along with its filename and content type."""
    content = file.file.read()
    return file.filename or "", content, file.content_type


def _single_currency(rows: list[ParsedTransaction]) -> str | None:
    """Return the shared currency when all valid rows use one currency."""
    currencies = {row.currency for row in rows}
    if len(currencies) == 1:
        return next(iter(currencies))
    return None


def _error_models(result: CsvParseResult) -> list[ValidationErrorResponse]:
    return [
        ValidationErrorResponse(
            row_number=error.row_number,
            field=error.field,
            message=error.message,
        )
        for error in result.errors
    ]


def _to_preview_response(result: CsvParseResult) -> CsvPreviewResponse:
    return CsvPreviewResponse(
        filename=result.filename,
        file_hash=result.file_hash,
        is_valid=result.is_valid,
        total_rows=result.total_rows,
        valid_row_count=result.valid_row_count,
        total_amount_cents=result.total_amount_cents,
        currency=_single_currency(result.valid_rows),
        valid_rows=[
            ParsedRowResponse(
                row_number=row.row_number,
                transaction_date=row.transaction_date,
                description=row.description,
                amount_cents=row.amount_cents,
                currency=row.currency,
                reference=row.reference,
            )
            for row in result.valid_rows
        ],
        errors=_error_models(result),
    )


def _find_existing_batch(db: Session, file_hash: str) -> ImportBatch | None:
    return db.scalar(select(ImportBatch).where(ImportBatch.file_hash == file_hash))


def _invalid_import_error(result: CsvParseResult) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        detail={
            "message": "CSV validation failed. Nothing was imported.",
            "filename": result.filename,
            "file_hash": result.file_hash,
            "total_rows": result.total_rows,
            "valid_row_count": result.valid_row_count,
            "errors": [error.model_dump() for error in _error_models(result)],
        },
    )


def _duplicate_import_error(batch: ImportBatch) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail={
            "message": "This file has already been imported.",
            "file_hash": batch.file_hash,
            "batch_id": batch.id,
            "filename": batch.filename,
        },
    )


def _create_batch(result: CsvParseResult) -> ImportBatch:
    batch = ImportBatch(
        filename=result.filename,
        file_hash=result.file_hash,
        source="csv",
        row_count=result.valid_row_count,
        total_amount_cents=result.total_amount_cents,
    )
    batch.transactions = [
        Transaction(
            row_number=row.row_number,
            transaction_date=row.transaction_date,
            description=row.description,
            amount_cents=row.amount_cents,
            currency=row.currency,
            reference=row.reference,
        )
        for row in result.valid_rows
    ]
    return batch


@router.post("/preview", response_model=CsvPreviewResponse)
def preview_import(file: Annotated[UploadFile, File(...)]) -> CsvPreviewResponse:
    """Validate an uploaded CSV and return preview rows without database writes."""
    filename, content, content_type = _read_upload(file)
    result = parse_transactions_csv(filename, content, content_type)
    return _to_preview_response(result)


@router.post(
    "/confirm",
    response_model=ImportConfirmResponse,
    status_code=status.HTTP_201_CREATED,
)
def confirm_import(
    file: Annotated[UploadFile, File(...)],
    db: Annotated[Session, Depends(get_db)],
) -> ImportConfirmResponse:
    """Revalidate an uploaded CSV and save it atomically if valid and new."""
    filename, content, content_type = _read_upload(file)
    result = parse_transactions_csv(filename, content, content_type)

    if not result.is_valid:
        raise _invalid_import_error(result)

    existing = _find_existing_batch(db, result.file_hash)
    if existing is not None:
        raise _duplicate_import_error(existing)

    batch = _create_batch(result)
    try:
        db.add(batch)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        existing = _find_existing_batch(db, result.file_hash)
        if existing is not None:
            raise _duplicate_import_error(existing) from exc
        logger.exception("Database integrity error while saving CSV import.")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Database error while saving the import. Nothing was saved.",
        ) from exc
    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception("Database error while saving CSV import.")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Database error while saving the import. Nothing was saved.",
        ) from exc

    currency = _single_currency(result.valid_rows)
    batch_response = ImportBatchResponse(
        id=batch.id,
        filename=batch.filename,
        file_hash=batch.file_hash,
        source=batch.source,
        row_count=batch.row_count,
        total_amount_cents=batch.total_amount_cents,
        currency=currency,
        created_at=batch.created_at,
    )
    summary = ImportSummaryResponse(
        transaction_count=len(batch.transactions),
        total_amount_cents=batch.total_amount_cents,
        currency=currency,
    )
    return ImportConfirmResponse(batch=batch_response, summary=summary)
