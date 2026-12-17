"""Response schemas for the saved transaction listing endpoint."""

from datetime import date, datetime

from pydantic import BaseModel


class TransactionListItemResponse(BaseModel):
    """A saved transaction together with its import batch identifier."""

    id: int
    batch_id: int
    batch_filename: str
    row_number: int
    transaction_date: date
    description: str
    amount_cents: int
    currency: str
    reference: str | None
    created_at: datetime


class TransactionListResponse(BaseModel):
    """Paginated list of saved transactions."""

    items: list[TransactionListItemResponse]
    total: int
    limit: int
    offset: int
