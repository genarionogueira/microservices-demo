"""Pydantic models for the trading service."""

from pydantic import BaseModel


class Trade(BaseModel):
    """Trade representing a fill against a deal."""

    id: str
    deal_id: str
    amount: float
    price: float
    side: str  # e.g. "buy" / "sell" or "lender" / "borrower"
    status: str
    created_at: str
    updated_at: str


class TradeEvent(BaseModel):
    """Trade event type (reserved for future streaming use)."""

    event_type: str
    trade: Trade


