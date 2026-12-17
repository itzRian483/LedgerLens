"""Saved transaction listing endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import ImportBatch, Transaction
from app.schemas.transactions import TransactionListItemResponse, TransactionListResponse

router = APIRouter(prefix="/api/transactions", tags=["transactions"])


@router.get("", response_model=TransactionListResponse)
def list_transactions(
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> TransactionListResponse:
    """Return saved transactions ordered newest first with pagination."""
    total = db.scalar(select(func.count()).select_from(Transaction)) or 0
    rows = db.execute(
        select(Transaction, ImportBatch.filename)
        .join(ImportBatch, Transaction.batch_id == ImportBatch.id)
        .order_by(Transaction.transaction_date.desc(), Transaction.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()

    items = [
        TransactionListItemResponse(
            id=transaction.id,
            batch_id=transaction.batch_id,
            batch_filename=batch_filename,
            row_number=transaction.row_number,
            transaction_date=transaction.transaction_date,
            description=transaction.description,
            amount_cents=transaction.amount_cents,
            currency=transaction.currency,
            reference=transaction.reference,
            created_at=transaction.created_at,
        )
        for transaction, batch_filename in rows
    ]
    return TransactionListResponse(items=items, total=total, limit=limit, offset=offset)
