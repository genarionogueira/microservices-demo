"""Pydantic models for the deals service."""

from pydantic import BaseModel


class Deal(BaseModel):
    """Deal type representing a potential loan."""
    id: str
    amount: float
    borrower: str
    status: str
    interest_rate: float
    term_months: int
    created_at: str
    updated_at: str


class DealEvent(BaseModel):
    """Deal event type for subscriptions."""
    event_type: str
    deal: Deal

