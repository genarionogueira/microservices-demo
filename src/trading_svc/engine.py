"""Trading engine for generating trades from deals.

This module implements the core business logic of the trading service:
    1. Subscribe to deal events from Redis Stream
    2. Queue deals for processing
    3. Process deals sequentially with incremental trade generation
    4. Persist trades to MongoDB

The trading engine simulates a marketplace where deals (funding requests) are
filled by generating multiple trades (funding commitments) that collectively
provide the requested amount over time.

Business Logic:
    When a deal is added:
        - Mark deal as "pending"
        - Add to processing queue
        - Generate trades incrementally (10-30% of remaining amount)
        - Each trade waits 0.5-1.0 seconds before being marked as "filled"
        - Continue until deal is fully executed
    
    This simulates:
        - Multiple funders participating in one deal
        - Market price discovery
        - Trade matching and execution over time
        - Sequential deal processing (one at a time)

Design Patterns:
    - Event-Driven: Reacts to events rather than being called directly
    - Background Service: Runs continuously processing events
    - Queue-Based Processing: Decouples event consumption from deal processing
    - Sequential Execution: Processes deals one at a time for simplicity
    - Restart Recovery: Resumes pending deals after service restart
"""

import asyncio
import json
import random
from datetime import datetime
from typing import Any, Dict, List, Optional

try:
    # Local development import path
    from service.datasources import MongoDBClient, RedisClient
    from service.event_consumer import EventConsumer
except ImportError:  # pragma: no cover - runtime fallback for Docker
    # Docker/runtime environment import path
    from src.service.datasources import MongoDBClient, RedisClient
    from src.service.event_consumer import EventConsumer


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
            "status": "pending",  # Trades start as pending, then marked as filled
            "created_at": now,
            "updated_at": now,
        }
        trades.append(trade)

    return trades


async def process_deal_incrementally(deal_id: str, deal_amount: float) -> None:
    """Process a deal by generating 1-5 trades and marking them filled sequentially.
    
    This function implements the batch-then-fill trading logic where a deal is filled
    through a fixed number (1-5) of pre-generated trades that are marked filled over time,
    simulating a real market where trades execute gradually.
    
    Algorithm (Batch Creation, Sequential Filling):
        1. Check if trades already exist for this deal (restart recovery)
        2. If no trades exist:
            a. Generate 1-5 trades using generate_trades_for_deal()
            b. Insert all trades into MongoDB with status="pending"
            c. Publish ADD events for all trades with progress info
        3. Find all pending trades (either newly created or from restart)
        4. For each pending trade sequentially:
            a. Wait random time (0.5-1.0 seconds) - simulates market execution time
            b. Update trade status to "filled" in MongoDB
            c. Publish UPDATE event with progress info
        5. Update deal status to "executed"
        6. Publish deal UPDATE event
    
    Args:
        deal_id: MongoDB ObjectId of the deal to process
        deal_amount: Total amount of the deal to be filled
    
    Restart Recovery:
        If the service restarts mid-processing, this function:
        - Queries existing trades for the deal
        - Finds trades still in "pending" status
        - Continues marking them as "filled" sequentially
        - This ensures no deal is left partially processed and no duplicate trades
    
    Error Handling:
        - Any exception during trade generation will propagate to the caller
        - The deal will remain in "pending" status and can be retried
        - Existing trades are not deleted (idempotent)
    
    Example:
        Deal: $100,000 with 3 trades
        Trade 1: $45,000 pending → wait 0.8s → filled (progress: 1/3, $45k)
        Trade 2: $30,000 pending → wait 0.6s → filled (progress: 2/3, $75k)
        Trade 3: $25,000 pending → wait 0.9s → filled (progress: 3/3, $100k)
        Total: $100,000 ✓
    
    Design Decisions:
        1. Fixed count (1-5): Limits visual complexity while showing progress
        2. Batch creation: All trades generated upfront for deterministic progress
        3. Sequential filling: Trades marked filled one at a time for visual effect
        4. Progress tracking: Each event includes cumulative progress information
        5. Restart-safe: Pre-generated trades make recovery simple
    """
    from bson import ObjectId
    
    # Step 1: Check if trades already exist for this deal (restart recovery)
    existing_trades = await MongoDBClient.find("trades", {"deal_id": deal_id})
    
    if not existing_trades:
        # New deal - generate all trades upfront using existing function
        print(f"Processing deal {deal_id}: Generating 1-5 trades for ${deal_amount:.2f}")
        
        # Use generate_trades_for_deal to create 1-5 trades
        trades_to_create = generate_trades_for_deal(
            deal={"_id": deal_id, "amount": deal_amount}
        )
        
        if not trades_to_create:
            print(f"Warning: No trades generated for deal {deal_id}")
            return
        
        print(f"  Generated {len(trades_to_create)} trades")
        
        # Step 2: Insert all trades into MongoDB with status="pending"
        trade_ids = []
        for trade_data in trades_to_create:
            trade_id = await MongoDBClient.insert_one("trades", trade_data)
            trade_data["_id"] = trade_id
            trade_ids.append(trade_id)
        
        # Step 3: Publish ADD events for all trades with progress info
        total_trades = len(trades_to_create)
        for idx, trade_data in enumerate(trades_to_create, start=1):
            # Calculate progress for this ADD event
            # For pending trades, amount_traded_so_far should be 0 (nothing filled yet)
            trade_with_progress = {
                **trade_data,
                "amount_traded_so_far": 0.0,
                "total_deal_amount": deal_amount,
                "trade_index": idx,
                "total_trades_count": total_trades
            }
            
            await RedisClient.publish("trades:stream", {
                "event_type": "ADD",
                "trade": json.dumps(trade_with_progress)
            })
            
            print(f"  Created pending trade {idx}/{total_trades}: ${trade_data['amount']:.2f} at {trade_data['price']}")
        
        # Reload trades from database for next step
        existing_trades = await MongoDBClient.find("trades", {"deal_id": deal_id})
    else:
        # Restart recovery - trades already exist
        print(f"Processing deal {deal_id}: Restart recovery, found {len(existing_trades)} existing trades")
    
    # Step 4: Find pending trades and mark them filled sequentially
    pending_trades = [t for t in existing_trades if t.get("status") == "pending"]
    total_trades = len(existing_trades)
    
    print(f"  {len(pending_trades)} pending trades to fill")
    
    for trade in pending_trades:
        trade_id = str(trade.get("_id", ""))
        trade_amount = trade.get("amount", 0.0)
        
        # Wait random time (0.5-1.0 seconds) - simulates market execution
        wait_time = random.uniform(0.5, 1.0)
        await asyncio.sleep(wait_time)
        
        # Update trade status to "filled"
        now = datetime.utcnow().isoformat() + "Z"
        await MongoDBClient.update_one(
            collection_name="trades",
            filter_dict={"_id": ObjectId(trade_id)},
            update_dict={"status": "filled", "updated_at": now}
        )
        
        # Calculate progress for UPDATE event
        # Query current state to get accurate cumulative data
        all_trades = await MongoDBClient.find("trades", {"deal_id": deal_id})
        filled_trades = [t for t in all_trades if t.get("status") == "filled"]
        amount_so_far = sum(t.get("amount", 0.0) for t in filled_trades)
        trades_filled_count = len(filled_trades)
        
        # Prepare trade data with progress for event
        trade_with_progress = {
            "_id": trade_id,
            "deal_id": deal_id,
            "amount": trade_amount,
            "price": trade.get("price", 0.0),
            "side": trade.get("side", ""),
            "status": "filled",
            "created_at": trade.get("created_at", ""),
            "updated_at": now,
            "amount_traded_so_far": amount_so_far,
            "total_deal_amount": deal_amount,
            "trade_index": trades_filled_count,
            "total_trades_count": total_trades
        }
        
        # Publish UPDATE event with progress
        await RedisClient.publish("trades:stream", {
            "event_type": "UPDATE",
            "trade": json.dumps(trade_with_progress)
        })
        
        print(f"  Filled trade {trades_filled_count}/{total_trades}: ${trade_amount:.2f} (total: ${amount_so_far:.2f}/${deal_amount:.2f}) after {wait_time:.2f}s")
    
    print(f"Deal {deal_id} fully executed")
    
    # Step 5: Update deal status to "executed"
    now = datetime.utcnow().isoformat() + "Z"
    await MongoDBClient.update_one(
        collection_name="deals",
        filter_dict={"_id": ObjectId(deal_id)},
        update_dict={"status": "executed", "updated_at": now}
    )
    
    # Step 6: Publish deal UPDATE event
    deal_data = await MongoDBClient.find_by_id("deals", deal_id)
    if deal_data:
        await RedisClient.publish("deals:stream", {
            "event_type": "UPDATE",
            "deal": json.dumps(deal_data)
        })


class TradingService(EventConsumer):
    """Background service that consumes deal events and generates trades sequentially.
    
    This service implements a queue-based sequential trading system where:
        1. Deal events are consumed from Redis Stream (via EventConsumer base)
        2. New deals are marked as "pending" and added to processing queue
        3. A separate processor loop processes deals one at a time
        4. Each deal is filled incrementally with trades generated over time
        5. Pending deals are recovered on startup (restart resilience)
    
    Design Pattern: Event Consumer + Queue-Based Processing
        The service separates event consumption from deal processing:
            - Event consumer (EventConsumer base): Consumes from Redis, adds to queue
            - Deal processor (_process_deals_loop): Processes queued deals sequentially
        
        This provides:
            - Loose coupling (services don't know about each other)
            - Resilience (if trading service is down, deals service still works)
            - Backpressure handling (queue prevents overwhelming the system)
            - Sequential processing (one deal at a time, simpler reasoning)
            - Async processing (doesn't block deal creation)
            - Zero data loss (event replay with persistent offsets)
            - Restart recovery (pending deals are resumed)
    
    Event Flow:
        Deals Service → Redis Stream → EventConsumer (base) → Queue → Processor Loop
                                                                            ↓
                                                                       MongoDB (trades)
                                                                            ↓
                                                                      GraphQL API
    
    Class Attributes:
        _deal_queue: asyncio.Queue holding deal IDs to process
        _processor_task: asyncio.Task running the deal processor loop
    
    Lifecycle:
        1. start(): Start event consumer + processor loop + recover pending deals
        2. handle_stream_message(): Add deals to queue
        3. _process_deals_loop(): Process queued deals sequentially
        4. stop(): Stop event consumer + processor loop
    
    Error Handling:
        - Invalid JSON: Logged and skipped (doesn't crash service)
        - Stream errors: Handled by EventConsumer (automatic retry)
        - Processing errors: Deal remains in queue for retry
        - CancelledError: Clean shutdown via EventConsumer
    """
    
    # Class-level queue and processor (singleton per service)
    _deal_queue: Optional[asyncio.Queue] = None
    _processor_task: Optional[asyncio.Task] = None
    _running_tasks: set = set()  # Track concurrent deal processing tasks
    
    @classmethod
    async def start(cls) -> None:
        """Start the trading service: event consumer, processor loop, and recovery.
        
        Startup sequence:
            1. Initialize the deal queue
            2. Start the deal processor loop
            3. Recover any pending deals from database (restart recovery)
            4. Start the event consumer (base class)
        
        This ensures that pending deals are recovered before new events arrive.
        """
        # Initialize queue if not already created
        if cls._deal_queue is None:
            cls._deal_queue = asyncio.Queue()
        
        # Start the deal processor loop
        if cls._processor_task is None:
            cls._processor_task = asyncio.create_task(cls._process_deals_loop())
            print("TradingService: Started deal processor loop")
        
        # Recover pending deals from database (restart recovery)
        await cls._recover_pending_deals()
        
        # Start the event consumer (base class handles _running flag and _task)
        await super().start()
        print("TradingService: Started event consumer")
    
    @classmethod
    async def stop(cls) -> None:
        """Stop the trading service: processor loop and event consumer.
        
        Shutdown sequence:
            1. Stop the event consumer (base class)
            2. Stop the deal processor loop
            3. Wait for processor to finish current deal
        
        This ensures graceful shutdown without losing in-flight deals.
        """
        # Stop the event consumer first (base class)
        await super().stop()
        print("TradingService: Stopped event consumer")
        
        # Stop the processor loop
        if cls._processor_task:
            cls._processor_task.cancel()
            try:
                await cls._processor_task
            except asyncio.CancelledError:
                pass
            cls._processor_task = None
            print("TradingService: Stopped deal processor loop")
    
    @classmethod
    async def _recover_pending_deals(cls) -> None:
        """Recover pending deals on startup for restart resilience.
        
        Queries MongoDB for deals with status="pending" and adds them to the
        processing queue. This ensures that deals interrupted by service restart
        are resumed and completed.
        
        Recovery Logic:
            1. Query all deals with status="pending"
            2. For each pending deal:
                a. Calculate remaining amount (deal.amount - sum(existing trades))
                b. If remaining amount > 0, add to queue for processing
                c. If remaining amount = 0, mark as "executed" (race condition fix)
        
        This is called during startup before the event consumer starts, ensuring
        pending deals are in the queue before new events arrive.
        """
        try:
            # Query pending deals
            pending_deals = await MongoDBClient.find("deals", {"status": "pending"})
            
            if pending_deals:
                print(f"TradingService: Recovering {len(pending_deals)} pending deals")
                
                for deal in pending_deals:
                    deal_id = deal.get("_id", "")
                    deal_amount = deal.get("amount", 0.0)
                    
                    # Calculate remaining amount
                    existing_trades = await MongoDBClient.find("trades", {"deal_id": deal_id})
                    total_executed = sum(trade.get("amount", 0.0) for trade in existing_trades)
                    remaining_amount = round(deal_amount - total_executed, 2)
                    
                    if remaining_amount > 0.01:
                        # Still has remaining amount, add to queue
                        await cls._deal_queue.put((deal_id, deal_amount))
                        print(f"  Recovered deal {deal_id}: ${remaining_amount:.2f} remaining")
                    else:
                        # Already fully executed, mark as executed
                        from bson import ObjectId
                        now = datetime.utcnow().isoformat() + "Z"
                        await MongoDBClient.update_one(
                            collection_name="deals",
                            filter_dict={"_id": ObjectId(deal_id)},  # Convert string to ObjectId
                            update_dict={"status": "executed", "updated_at": now}
                        )
                        print(f"  Deal {deal_id} was already executed, updated status")
        except Exception as e:
            print(f"TradingService: Error recovering pending deals: {e}")
            # Don't crash startup, continue with normal operation
    
    @classmethod
    async def _process_deal_task(cls, deal_id: str, deal_amount: float) -> None:
        """Async wrapper to process a deal with error handling.
        
        This wrapper is called as a concurrent task for each deal. It handles
        errors gracefully and ensures proper logging.
        
        Args:
            deal_id: MongoDB ObjectId of the deal to process
            deal_amount: Total amount of the deal to be filled
        """
        try:
            print(f"TradingService: Processing deal {deal_id} from queue")
            await process_deal_incrementally(deal_id, deal_amount)
            print(f"TradingService: Completed deal {deal_id}")
        except Exception as e:
            print(f"TradingService: Error processing deal {deal_id}: {e}")
            import traceback
            traceback.print_exc()
            # Don't re-queue, deal will be recovered on restart if still pending

    @classmethod
    async def _process_deals_loop(cls) -> None:
        """Process deals from the queue concurrently.
        
        This is the main processor loop that:
            1. Dequeues deals as they arrive
            2. Spawns concurrent tasks to process each deal
            3. Continues until stopped
        
        Concurrent Processing:
            Multiple deals are processed at the same time. This provides:
                - Higher throughput (deals don't wait for each other)
                - Realistic simulation of parallel market activity
                - Better resource utilization
                - Independent deal execution with random waits
        
        Error Handling:
            If processing a deal fails, the error is logged and the loop continues.
            The deal can be manually re-queued or will be recovered on next restart
            if it's still in "pending" status.
        
        Graceful Shutdown:
            On CancelledError (from stop()), the loop exits cleanly. Running tasks
            will be cancelled and any deals in progress will be recovered on restart.
        """
        print("TradingService: Deal processor loop started (concurrent mode)")
        
        try:
            while True:
                # Dequeue one deal (blocks until available)
                deal_id, deal_amount = await cls._deal_queue.get()
                
                # Create a task to process this deal concurrently
                # The task will run independently of other deals
                task = asyncio.create_task(
                    cls._process_deal_task(deal_id, deal_amount)
                )
                
                # Add callback to remove task from tracking set when done
                def remove_task(t: asyncio.Task) -> None:
                    cls._running_tasks.discard(t)
                
                task.add_done_callback(remove_task)
                
                # Track the task to prevent garbage collection
                cls._running_tasks.add(task)
                
                # Mark queue item as done immediately since we've spawned the task
                cls._deal_queue.task_done()
                
                print(f"TradingService: Spawned concurrent task for deal {deal_id}")
                
        except asyncio.CancelledError:
            print("TradingService: Deal processor loop stopping, cancelling running tasks")
            
            # Cancel all running deal processing tasks
            for task in cls._running_tasks:
                task.cancel()
            
            # Wait for all tasks to complete cancellation
            if cls._running_tasks:
                await asyncio.gather(*cls._running_tasks, return_exceptions=True)
            
            print("TradingService: Deal processor loop stopped")
            raise

    @classmethod
    def get_consumer_id(cls) -> str:
        """Return unique consumer ID for offset tracking.
        
        This ID is used to persist the consumer's position in the stream.
        All instances of TradingService share the same offset.
        
        Returns:
            str: Consumer identifier "trading-service"
        """
        return "trading-service"
    
    @classmethod
    def get_stream_name(cls) -> str:
        """Return Redis stream name to consume.
        
        Returns:
            str: Stream name "deals:stream"
        """
        return "deals:stream"
    
    @classmethod
    async def check_idempotency(cls, message_data: Dict[str, Any]) -> bool:
        """Check if deal is already fully executed (idempotency).
        
        With restart recovery support, we allow deals with partial trades to be
        re-processed. We only skip deals that are already marked as "executed".
        
        This prevents duplicate processing while supporting restart recovery:
            - If deal is "executed": Skip (already completed)
            - If deal is "pending": Process (might be restart recovery)
            - If deal is "": Process (new deal)
        
        Args:
            message_data: Event data from Redis Stream
        
        Returns:
            bool: True if deal is already executed (skip message)
                  False if deal needs processing (process message)
        """
        # Only check idempotency for ADD events
        event_type = message_data.get("event_type", "")
        if event_type != "ADD":
            return False  # Let handle_stream_message filter it out
        
        # Extract deal JSON
        deal_json = message_data.get("deal", "{}")
        try:
            deal_data = json.loads(deal_json)
        except json.JSONDecodeError:
            return False  # Invalid JSON, let handle_stream_message handle it
        
        # Extract deal ID
        deal_id = deal_data.get("_id") or deal_data.get("id") or ""
        if not deal_id:
            return False  # No ID, let handle_stream_message handle it
        
        # Check current deal status
        deal = await MongoDBClient.find_by_id("deals", deal_id)
        if deal and deal.get("status") == "executed":
            print(f"Deal {deal_id} already executed, skipping (idempotent)")
            return True  # Skip - already completed
        
        return False  # Not executed yet, needs processing

    @classmethod
    async def handle_stream_message(cls, message_data: Dict[str, Any]) -> None:
        """Process a single event from the deals stream by adding to queue.
        
        This is the event handler that reacts to deal changes. It adds new deals
        to the processing queue for sequential execution by the processor loop.
        
        Processing Steps:
            1. Check event type (only process ADD)
            2. Parse deal JSON from event
            3. Mark deal as "pending"
            4. Add deal to processing queue
            5. Processor loop will handle actual trade generation
        
        Args:
            message_data: Event data from Redis Stream containing:
                         - event_type: "ADD", "UPDATE", or "DELETE"
                         - deal: JSON-serialized deal data
        
        Error Handling:
            - Invalid JSON: Logged and skipped (doesn't crash service)
            - Database errors: Propagate to EventConsumer._consumer_loop for retry
        
        Design Decision - Queue-Based:
            Instead of processing deals immediately, we add them to a queue.
            This decouples event consumption from deal processing and enables:
                - Sequential processing (one deal at a time)
                - Backpressure handling (queue prevents overwhelming)
                - Graceful shutdown (can finish current deal)
        
        Example Event:
            {
                "event_type": "ADD",
                "deal": "{\"_id\": \"123\", \"amount\": 50000, ...}"
            }
        
        Note:
            Idempotency checking is handled by check_idempotency() in the base
            class, which is called BEFORE this method.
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

        # Extract deal ID and amount
        deal_id = deal_data.get("_id") or deal_data.get("id") or ""
        deal_amount = deal_data.get("amount", 0.0)
        
        if not deal_id or deal_amount <= 0:
            print(f"TradingService: Invalid deal data (id={deal_id}, amount={deal_amount}), skipping")
            return
        
        # Step 1: Mark deal as "pending" (captured by trading service)
        # NOTE: deal_id is a string, but we need ObjectId for MongoDB _id field
        from bson import ObjectId
        now = datetime.utcnow().isoformat() + "Z"
        await MongoDBClient.update_one(
            collection_name="deals",
            filter_dict={"_id": ObjectId(deal_id)},  # Convert string to ObjectId
            update_dict={"status": "pending", "updated_at": now}
        )
        
        # Publish UPDATE event so deal subscriptions see the status change
        deal_data["status"] = "pending"
        deal_data["updated_at"] = now
        await RedisClient.publish("deals:stream", {
            "event_type": "UPDATE",
            "deal": json.dumps(deal_data)
        })
        
        # Step 2: Add deal to processing queue
        # The processor loop will dequeue and process it sequentially
        await cls._deal_queue.put((deal_id, deal_amount))
        print(f"TradingService: Queued deal {deal_id} (${deal_amount:.2f}) for processing")


