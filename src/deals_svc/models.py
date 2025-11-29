"""Domain models for the deals service.

This module defines the Pydantic models representing the core business entities
of the deals service. These models serve multiple purposes:
    - Data validation (Pydantic validates field types and constraints)
    - Documentation (field types are self-documenting)
    - Serialization (easy conversion to/from JSON)
    - GraphQL schema generation (auto-converted to Strawberry types)

Domain Context:
    A "Deal" represents a loan application or funding opportunity. Deals flow through
    a pipeline from origination to trading. The deals service manages the lifecycle
    of these opportunities.

Design Pattern: Pydantic Models as Domain Models
    Using Pydantic models ensures data integrity throughout the service. All data
    entering the system (from API, database, events) is validated against these models.
"""

from pydantic import BaseModel


class Deal(BaseModel):
    """Domain model representing a loan deal or funding opportunity.
    
    A Deal captures all the key information about a potential loan transaction:
        - Financial terms (amount, interest rate, term)
        - Borrower information
        - Current status in the pipeline
        - Audit timestamps
    
    Lifecycle States (status field):
        - "pending": Deal has been originated, awaiting review
        - "approved": Deal has been approved for funding
        - "funded": Deal has been fully funded via trades
        - "rejected": Deal did not meet criteria
        - "cancelled": Deal was cancelled before completion
    
    Persistence:
        Stored in MongoDB "deals" collection with _id mapped to this id field.
    
    Events:
        Changes to deals are published to "deals:stream" Redis stream for
        other services to consume (e.g., trading service generates trades
        when new deals are added).
    
    Attributes:
        id: Unique identifier (MongoDB ObjectId as string)
        amount: Total loan amount in dollars (e.g., 50000.00)
        borrower: Name of the borrowing entity (e.g., "Acme Corporation")
        status: Current state in the deal pipeline (e.g., "pending")
        interest_rate: Annual interest rate as percentage (e.g., 5.75 = 5.75%)
        term_months: Loan term length in months (e.g., 36 = 3 years)
        created_at: ISO 8601 timestamp when deal was created (UTC)
        updated_at: ISO 8601 timestamp of last modification (UTC)
    
    Example:
        deal = Deal(
            id="507f1f77bcf86cd799439011",
            amount=50000.00,
            borrower="Acme Corporation",
            status="pending",
            interest_rate=5.75,
            term_months=36,
            created_at="2025-11-28T10:30:00Z",
            updated_at="2025-11-28T10:30:00Z"
        )
    """
    id: str
    amount: float
    borrower: str
    status: str
    interest_rate: float
    term_months: int
    created_at: str
    updated_at: str


class DealEvent(BaseModel):
    """Event model for deal lifecycle events in subscriptions.
    
    Used in GraphQL subscriptions to notify clients of deal changes in real-time.
    Events are published to Redis Streams and consumed by subscribers.
    
    Event Types:
        - "ADD": New deal was created (triggers trade generation)
        - "UPDATE": Deal was modified (status change, etc.)
        - "DELETE": Deal was removed from the system
    
    Attributes:
        event_type: Type of event ("ADD", "UPDATE", or "DELETE")
        deal: The deal that changed (complete Deal object)
    
    Example Event Flow:
        1. Deal added via mutation or origination service
        2. Published to "deals:stream" as {"event_type": "ADD", "deal": {...}}
        3. Trading service consumes event and generates trades
        4. GraphQL subscribers receive DealEvent via subscription
    
    GraphQL Subscription:
        subscription {
            dealUpdates {
                eventType
                deal {
                    id
                    amount
                    borrower
                    status
                }
            }
        }
    """
    event_type: str
    deal: Deal

