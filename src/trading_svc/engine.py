"""Trading engine for generating trades from deals.

This module implements the core business logic of the trading service:
    1. Subscribe to deal events from Redis Stream
    2. Generate trades to fill each deal
    3. Persist trades to MongoDB

The trading engine simulates a marketplace where deals (funding requests) are
filled by generating multiple trades (funding commitments) that collectively
provide the requested amount.

Business Logic:
    When a deal is added:
        - Generate 1-5 trades for the deal
        - Split the deal amount across trades
        - Assign random prices to simulate market conditions
        - Ensure total trade amounts match deal amount (within rounding)
    
    This simulates:
        - Multiple funders participating in one deal
        - Market price discovery
        - Trade matching and execution

Design Patterns:
    - Event-Driven: Reacts to events rather than being called directly
    - Background Service: Runs continuously processing events
    - Pure Functions: Trade generation is side-effect free (testable)
    - Separation of Concerns: Algorithm vs infrastructure (generate vs persist)
"""

import asyncio
import json
import random
from datetime import datetime
from typing import Any, Dict, List, Optional

try:
    # Local development import path
    from service.datasources import MongoDBClient, RedisClient
except ImportError:  # pragma: no cover - runtime fallback for Docker
    # Docker/runtime environment import path
    from src.service.datasources import MongoDBClient, RedisClient


def generate_trades_for_deal(
    deal: Dict[str, Any],
    rng: Optional[random.Random] = None,
) -> List[Dict[str, Any]]:
    """Generate trades to fill a deal's funding amount.
    
    This is the core business logic of the trading service. Given a deal, it
    generates 1-5 trades that collectively provide the deal's requested amount.
    
    Algorithm:
        1. Decide how many trades (random between 1-5)
        2. Generate random weights for amount distribution
        3. Normalize weights to sum to 1.0
        4. Allocate amounts based on weights (rounded to cents)
        5. Adjust last trade to account for rounding errors
        6. Generate random prices and sides for each trade
    
    Args:
        deal: Deal dictionary with "_id" or "id" and "amount" fields
        rng: Optional random.Random instance (for testing/determinism)
    
    Returns:
        List of trade dictionaries ready for MongoDB insertion
        Empty list if deal amount is invalid
    
    Example:
        deal = {"_id": "123", "amount": 100000.00}
        trades = generate_trades_for_deal(deal)
        # Might return:
        # [
        #   {"deal_id": "123", "amount": 45000.00, "price": 98.5, ...},
        #   {"deal_id": "123", "amount": 30000.00, "price": 101.2, ...},
        #   {"deal_id": "123", "amount": 25000.00, "price": 99.8, ...}
        # ]
        # Total: 100000.00 (matches deal amount)
    
    Design Decisions:
        
        1. Pure Function:
           No side effects (no database calls, no global state). This makes it:
               - Easy to test (no mocking required)
               - Easy to reason about (predictable behavior)
               - Reusable in different contexts
        
        2. Rounding Adjustment:
           When splitting amounts, rounding errors accumulate. We adjust the last
           trade to ensure sum(trade.amount) == deal.amount exactly.
           
           Without adjustment:
               Deal: $100.00
               Weights: [0.33, 0.33, 0.34]
               Amounts: [$33.00, $33.00, $34.00] = $100.00 ✓
           
           With rounding issues:
               Weights: [0.333, 0.333, 0.334]
               Raw amounts: [$33.30, $33.30, $33.40] = $100.00
               Rounded: [$33.30, $33.30, $33.40] = $100.00 ✓
           
           The adjustment handles edge cases where rounding causes $0.01 differences.
        
        3. Random Price Range:
           Prices between 90-110 simulate market conditions where trades execute
           slightly above or below par (100). In real markets:
               - < 100: Discount (higher yield)
               - = 100: Par (standard)
               - > 100: Premium (lower yield)
        
        4. Trade Sides:
           "buy" and "sell" simulate market direction. In a real system:
               - buy: Funder is buying the loan
               - sell: Originator is selling the loan
    
    Note:
        This function is pure and side-effect free for testability. The actual
        persistence happens in the TradingService event handler.
    """
    # Use provided RNG or create default (allows deterministic testing)
    rng = rng or random.Random()

    # Extract deal ID and amount
    deal_id = str(deal.get("_id") or deal.get("id") or "")
    total_amount = float(deal.get("amount", 0.0))
    
    # Validate amount
    if total_amount <= 0:
        return []

    # Step 1: Decide how many trades to generate (1-5)
    # More trades = more distributed funding sources
    num_trades = rng.randint(1, 5)

    # Step 2: Generate random weights for each trade
    # These determine what fraction of the deal each trade fills
    weights = [rng.random() for _ in range(num_trades)]
    weight_sum = sum(weights)
    
    # Step 3: Normalize weights to sum to 1.0
    # Now each weight represents a percentage of the total amount
    normalized = [w / weight_sum for w in weights]

    # Step 4: Allocate amounts based on weights
    # Round to cents (2 decimal places) for currency precision
    raw_amounts = [round(total_amount * w, 2) for w in normalized]
    
    # Step 5: Fix rounding errors
    # Due to rounding, sum(raw_amounts) might not exactly equal total_amount
    # Calculate the difference and add it to the last trade
    diff = round(total_amount - sum(raw_amounts), 2)
    raw_amounts[-1] = round(raw_amounts[-1] + diff, 2)

    # Generate timestamp for all trades (same time)
    now = datetime.utcnow().isoformat() + "Z"
    
    # Possible trade sides (simulates market direction)
    sides = ["buy", "sell"]

    # Step 6: Create trade documents
    trades: List[Dict[str, Any]] = []
    for amt in raw_amounts:
        # Skip zero or negative amounts (shouldn't happen, but be defensive)
        if amt <= 0:
            continue

        trade: Dict[str, Any] = {
            "deal_id": deal_id,  # Link to parent deal
            "amount": amt,  # Trade amount (part of deal total)
            "price": round(rng.uniform(90.0, 110.0), 2),  # Simulated market price
            "side": rng.choice(sides),  # Random buy/sell
            "status": "filled",  # Trades are immediately filled (simplified)
            "created_at": now,
            "updated_at": now,
        }
        trades.append(trade)

    return trades


class TradingService:
    """Background service that consumes deal events and generates trades.
    
    This service implements the event-driven pattern where it:
        1. Subscribes to "deals:stream" Redis Stream
        2. Processes each ADD event (new deal)
        3. Generates trades to fill the deal
        4. Persists trades to MongoDB
    
    Design Pattern: Event Consumer
        Instead of the deals service calling this service directly (tight coupling),
        the trading service listens for events. This provides:
            - Loose coupling (services don't know about each other)
            - Resilience (if trading service is down, deals service still works)
            - Scalability (can run multiple trading service instances)
            - Async processing (doesn't block deal creation)
    
    Event Flow:
        Deals Service → Redis Stream → This Service → MongoDB (trades)
                                                    ↓
                                              GraphQL API (queryable trades)
    
    Class Attributes:
        _task: The asyncio.Task running the event consumption loop
        _running: Boolean flag controlling the loop
        _stream_name: Name of the Redis Stream to subscribe to
    
    Lifecycle:
        1. Service factory calls start() during app startup
        2. Trading loop begins consuming events
        3. Continues until stop() is called during shutdown
    
    Error Handling:
        - Invalid JSON: Logged and skipped (doesn't crash service)
        - Stream errors: Handled by RedisClient.subscribe_stream (automatic retry)
        - CancelledError: Clean shutdown
    """

    # Class-level state (singleton pattern)
    _task: Optional[asyncio.Task] = None
    _running: bool = False
    _stream_name: str = "deals:stream"

    @classmethod
    async def start(cls) -> None:
        """Start the trading service event consumer.
        
        Begins the background loop that processes deal events. Idempotent - safe
        to call multiple times.
        
        Note:
            Called automatically by the service factory during app startup.
        """
        # Idempotency check
        if cls._running:
            return
        
        cls._running = True
        cls._task = asyncio.create_task(cls._trading_loop())

    @classmethod
    async def stop(cls) -> None:
        """Stop the trading service event consumer.
        
        Gracefully shuts down the trading loop by cancelling the task and
        waiting for it to complete. Idempotent - safe to call multiple times.
        
        Note:
            Called automatically by the service factory during app shutdown.
        """
        cls._running = False
        if cls._task:
            cls._task.cancel()
            try:
                await cls._task
            except asyncio.CancelledError:
                # Expected during cancellation
                pass

    @classmethod
    def is_running(cls) -> bool:
        """Check if the trading service is currently running.
        
        Returns:
            bool: True if processing events, False otherwise
        
        Note:
            Used by health check endpoint to report trading service status.
        """
        return cls._running

    @classmethod
    async def _trading_loop(cls) -> None:
        """Main event consumption loop with persistent offset tracking.
        
        FIXED: This version persists the last processed message ID to MongoDB
        and reloads it after restarts or errors, ensuring no messages are lost.
        
        This loop:
            1. Loads the last processed offset from MongoDB (or starts from "0")
            2. Subscribes to "deals:stream" starting from the saved offset
            3. Processes each event through handle_stream_message
            4. Saves the offset after each successful processing
            5. Continues until stopped or cancelled
        
        Event Replay Design:
            We now use persistent offsets instead of "$" (only new messages).
            On startup, we load the last processed message ID from MongoDB and
            resume from there. If no offset exists (first run), we start from "0"
            to process all historical messages.
            
            This ensures that messages published while the service was down are
            NOT lost - they will be replayed when the service restarts.
        
        Idempotency:
            The handle_stream_message method checks if trades already exist for
            a deal before generating new ones, preventing duplicate processing.
        
        Error Handling:
            - CancelledError: Breaks loop cleanly (expected during shutdown)
            - Other exceptions: Reloads offset from MongoDB before retrying
            - Transient errors don't stop the service (resilience)
        
        Note:
            Private method (_prefix) - only called internally by start().
        """
        # Load last processed offset from MongoDB (resume from where we left off)
        start_id = await MongoDBClient.load_consumer_offset(
            consumer_id="trading-service",
            stream_name=cls._stream_name
        ) or "0"  # Start from beginning if first run
        
        print(f"TradingService starting from message ID: {start_id}")
        
        while cls._running:
            try:
                # Subscribe to deal events stream
                # FIXED: Changed _message_id to message_id (we need it for offset tracking!)
                async for message_id, message_data in RedisClient.subscribe_stream(
                    stream_name=cls._stream_name,
                    start_id=start_id,
                    block_ms=1000,  # Block up to 1 second waiting for events
                    count=10,  # Process up to 10 events per batch
                ):
                    # Process the event
                    await cls.handle_stream_message(message_data)
                    
                    # Save offset after successful processing
                    # This ensures we resume from here on restart
                    await MongoDBClient.save_consumer_offset(
                        consumer_id="trading-service",
                        stream_name=cls._stream_name,
                        message_id=message_id
                    )
                    
                    # Update start_id for next iteration
                    # (in case subscribe_stream breaks and restarts)
                    start_id = message_id
                    
            except asyncio.CancelledError:
                # Service is shutting down - exit loop cleanly
                break
                
            except Exception as exc:
                # Transient error - reload offset and retry
                print(f"TradingService error: {exc}")
                
                # CRITICAL: Reload offset before retry to avoid losing position
                loaded_offset = await MongoDBClient.load_consumer_offset(
                    consumer_id="trading-service",
                    stream_name=cls._stream_name
                )
                if loaded_offset:
                    start_id = loaded_offset
                
                # Back off briefly before retrying
                await asyncio.sleep(1.0)

    @classmethod
    async def handle_stream_message(cls, message_data: Dict[str, Any]) -> None:
        """Process a single event from the deals stream.
        
        This is the event handler that reacts to deal changes. Currently only
        processes ADD events (new deals), ignoring UPDATE and DELETE events.
        
        Processing Steps:
            1. Check event type (only process ADD)
            2. Parse deal JSON from event
            3. Generate trades for the deal
            4. Persist each trade to MongoDB
        
        Args:
            message_data: Event data from Redis Stream containing:
                         - event_type: "ADD", "UPDATE", or "DELETE"
                         - deal: JSON-serialized deal data
        
        Error Handling:
            - Invalid JSON: Logged and skipped (doesn't crash service)
            - Database errors: Propagate to _trading_loop for retry logic
        
        Design Decision - Only Process ADD:
            We currently ignore UPDATE and DELETE events because:
                - Trades are immutable once created
                - Deal updates don't affect existing trades
                - Deal deletion doesn't require trade deletion (audit trail)
            
            Future enhancements could process DELETE to mark trades as void.
        
        Example Event:
            {
                "event_type": "ADD",
                "deal": "{\"_id\": \"123\", \"amount\": 50000, ...}"
            }
        
        Note:
            This method is synchronous with respect to the event stream - it
            fully processes one event before fetching the next. This ensures
            ordered processing but limits throughput. For higher throughput,
            consider parallel processing with asyncio.gather.
        """
        # Extract event type
        event_type = message_data.get("event_type", "")
        
        # Only process ADD events (new deals)
        if event_type != "ADD":
            return

        # Extract JSON-serialized deal data
        deal_json = message_data.get("deal", "{}")
        
        try:
            # Parse deal JSON
            deal_data = json.loads(deal_json)
        except json.JSONDecodeError:
            # Malformed event - log and skip (don't crash)
            print("TradingService received invalid deal JSON; skipping")
            return

        # Extract deal ID for idempotency checking
        deal_id = deal_data.get("_id") or deal_data.get("id") or ""
        
        # Idempotency check: Check if trades already exist for this deal
        # This prevents duplicate trade generation if we replay a message
        # (e.g., after service restart or error recovery)
        existing_trades = await MongoDBClient.find("trades", {"deal_id": deal_id}, limit=1)
        if existing_trades:
            print(f"Deal {deal_id} already has trades, skipping (idempotent)")
            return

        # Generate trades for this deal (pure function, no side effects)
        trades = generate_trades_for_deal(deal_data)
        
        # Persist each trade to MongoDB
        # Note: This could be optimized with insert_many for batch inserts
        for trade in trades:
            await MongoDBClient.insert_one("trades", trade)
        
        # Note: We don't need a separate "mark as processed" step
        # because the existence of trades IS the processed state


