"""Request and response schemas for expected payment endpoints."""

from datetime import date, datetime

from pydantic import BaseModel, StrictStr


class ExpectedPaymentCreate(BaseModel):
    """Manual expected-payment input using a decimal amount string."""

    expected_date: date
    description: StrictStr
    amount: StrictStr
    currency: StrictStr
    reference: StrictStr | None = None


class ExpectedPaymentResponse(BaseModel):
    """A persisted expected incoming payment."""

    id: int
    expected_date: date
    description: str
    amount_cents: int
    currency: str
    reference: str | None
    created_at: datetime


class ExpectedPaymentListResponse(BaseModel):
    """Paginated list of expected payments."""

    items: list[ExpectedPaymentResponse]
    total: int
    limit: int
    offset: int


class ExpectedPaymentImportResponse(BaseModel):
    """Result of importing a CSV file of expected payments."""

    imported_count: int
    items: list[ExpectedPaymentResponse]
