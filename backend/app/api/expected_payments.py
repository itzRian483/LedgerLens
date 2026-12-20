"""Expected incoming payment API endpoints."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import ExpectedPayment
from app.schemas.expected_payments import (
    ExpectedPaymentCreate,
    ExpectedPaymentImportResponse,
    ExpectedPaymentListResponse,
    ExpectedPaymentResponse,
)
from app.schemas.imports import ValidationErrorResponse
from app.services.expected_payments import (
    ExpectedPaymentValidationError,
    ExpectedPaymentValues,
    parse_expected_payments_csv,
    validate_expected_payment,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/expected-payments", tags=["expected-payments"])


def _error_models(
    errors: list[ExpectedPaymentValidationError],
) -> list[ValidationErrorResponse]:
    return [
        ValidationErrorResponse(
            row_number=error.row_number,
            field=error.field,
            message=error.message,
        )
        for error in errors
    ]


def _validation_error(
    message: str,
    errors: list[ExpectedPaymentValidationError],
) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        detail={
            "message": message,
            "errors": [error.model_dump() for error in _error_models(errors)],
        },
    )


def _to_response(expected_payment: ExpectedPayment) -> ExpectedPaymentResponse:
    return ExpectedPaymentResponse(
        id=expected_payment.id,
        expected_date=expected_payment.expected_date,
        description=expected_payment.description,
        amount_cents=expected_payment.amount_cents,
        currency=expected_payment.currency,
        reference=expected_payment.reference,
        created_at=expected_payment.created_at,
    )


def _create_model(values: ExpectedPaymentValues) -> ExpectedPayment:
    return ExpectedPayment(
        expected_date=values.expected_date,
        description=values.description,
        amount_cents=values.amount_cents,
        currency=values.currency,
        reference=values.reference,
    )


@router.get("", response_model=ExpectedPaymentListResponse)
def list_expected_payments(
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ExpectedPaymentListResponse:
    """Return expected payments ordered by expected date newest first."""
    total = db.scalar(select(func.count()).select_from(ExpectedPayment)) or 0
    rows = (
        db.execute(
            select(ExpectedPayment)
            .order_by(ExpectedPayment.expected_date.desc(), ExpectedPayment.id.desc())
            .limit(limit)
            .offset(offset)
        )
        .scalars()
        .all()
    )
    return ExpectedPaymentListResponse(
        items=[_to_response(row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "",
    response_model=ExpectedPaymentResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_expected_payment(
    payload: ExpectedPaymentCreate,
    db: Annotated[Session, Depends(get_db)],
) -> ExpectedPaymentResponse:
    """Validate and save one expected incoming payment."""
    values, errors = validate_expected_payment(
        expected_date=payload.expected_date,
        description=payload.description,
        amount=payload.amount,
        currency=payload.currency,
        reference=payload.reference,
    )
    if errors or values is None:
        raise _validation_error("Expected payment validation failed.", errors)

    expected_payment = _create_model(values)
    try:
        db.add(expected_payment)
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception("Database error while saving expected payment.")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Database error while saving the expected payment. Nothing was saved.",
        ) from exc

    return _to_response(expected_payment)


@router.post(
    "/import",
    response_model=ExpectedPaymentImportResponse,
    status_code=status.HTTP_201_CREATED,
)
def import_expected_payments(
    file: Annotated[UploadFile, File(...)],
    db: Annotated[Session, Depends(get_db)],
) -> ExpectedPaymentImportResponse:
    """Validate an expected-payment CSV and save all rows atomically when valid."""
    filename = file.filename or ""
    content = file.file.read()
    result = parse_expected_payments_csv(filename, content)

    if not result.is_valid:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "message": "Expected payment CSV validation failed. Nothing was imported.",
                "filename": result.filename,
                "total_rows": result.total_rows,
                "valid_row_count": result.valid_row_count,
                "errors": [error.model_dump() for error in _error_models(result.errors)],
            },
        )

    expected_payments = [_create_model(row) for row in result.valid_rows]
    try:
        db.add_all(expected_payments)
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception("Database error while saving expected payments.")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Database error while saving expected payments. Nothing was saved.",
        ) from exc

    return ExpectedPaymentImportResponse(
        imported_count=len(expected_payments),
        items=[_to_response(payment) for payment in expected_payments],
    )
