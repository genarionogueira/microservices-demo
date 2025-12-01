"""Domain models for the trading service.

This module defines the Pydantic models for the trading service's core business
entities. These models represent trades - the individual transactions that fulfill
loan deals.

Domain Context:
    When a deal is originated, it represents a funding opportunity. The trading
    service "fills" that deal by generating one or more trades that collectively
    provide the funding. This simulates a marketplace where:
        - Deals are funding requests
        - Trades are funding commitments
        - Multiple trades can fulfill one deal
    
    Example: A $100K deal might be filled by:
        - Trade 1: $40K at price $98
        - Trade 2: $35K at price $101
        - Trade 3: $25K at price $99

Design Pattern: Event-Driven Architecture
    The trading service reacts to deal events (from Redis Stream) rather than
    being called directly. This decouples services and enables:
        - Independent scaling
        - Resilience (if trading service is down, deals still work)
        - Easy addition of new event consumers
"""

from typing import Optional
from pydantic import BaseModel


class Trade(BaseModel):
    """Domain model representing a trade that fills part of a deal.
    
    A Trade represents a single transaction that provides funding for a deal.
    Multiple trades can be generated for one deal, splitting the total amount
    across different funders, prices, or conditions.
    
    Persistence:
        Stored in MongoDB "trades" collection with _id mapped to this id field.
    
    Relationship to Deals:
        - Each trade references one deal via deal_id (many-to-one)
        - Deals can be queried with their trades via GraphQL federation
        - Trading service extends Deal type with trades field
    
    Attributes:
        id: Unique identifier (MongoDB ObjectId as string)
        deal_id: Reference to the deal this trade fills (MongoDB ObjectId as string)
        amount: Trade amount in dollars (part of the total deal amount)
        price: Execution price (simulated market price, e.g., 98.5 = 98.5% of par)
        side: Transaction side - "buy" or "sell" (simulates market direction)
        status: Trade status (e.g., "filled", "pending", "cancelled")
        created_at: ISO 8601 timestamp when trade was created (UTC)
        updated_at: ISO 8601 timestamp of last modification (UTC)
    
    Example:
        trade = Trade(
            id="507f1f77bcf86cd799439012",
            deal_id="507f1f77bcf86cd799439011",
            amount=25000.00,
            price=99.5,
            side="buy",
            status="filled",
            created_at="2025-11-28T10:30:01Z",
            updated_at="2025-11-28T10:30:01Z"
        )
    
    Trade Generation Logic:
        See engine.py for the algorithm that generates trades from deals.
        The algorithm:
            1. Splits deal amount into 1-5 random trades
            2. Assigns random prices to each trade
            3. Ensures total trade amounts equal deal amount (within rounding)
    """
    id: str
    deal_id: str
    amount: float
    price: float
    side: str  # "buy" or "sell" (simulates market direction)
    status: str
    created_at: str
    updated_at: str
    # Progress tracking fields (optional - only present in subscription events, not persisted)
    amount_traded_so_far: Optional[float] = None  # Cumulative amount up to this trade
    total_deal_amount: Optional[float] = None     # Full deal amount for context
    trade_index: Optional[int] = None             # Position: 1, 2, 3, etc.
    total_trades_count: Optional[int] = None      # Total number of trades for this deal


class TradeEvent(BaseModel):
    """Event model for trade lifecycle events.
    
    Reserved for future use when trade streaming is implemented. Would enable
    real-time notifications of trade execution similar to deal events.
    
    Potential Event Types:
        - "FILL": Trade was executed
        - "CANCEL": Trade was cancelled
        - "UPDATE": Trade details changed
    
    Attributes:
        event_type: Type of event
        trade: The trade that changed
    
    Note:
        Currently unused but included for symmetry with DealEvent and future
        extensibility. If trade updates become important, this model is ready
        to support subscriptions to trade changes.
    """
    event_type: str
    trade: Trade


