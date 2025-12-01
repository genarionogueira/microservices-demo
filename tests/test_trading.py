import asyncio
import json
import random
import time

import pytest
import strawberry

from trading_svc.models import Trade as TradeModel
from trading_svc.resolvers import Query
from trading_svc.engine import TradingService, generate_trades_for_deal, process_deal_incrementally

try:
    # Local development, when src is on PYTHONPATH
    from service.context import GraphQLContext
    from service.datasources import MongoDBClient, RedisClient
except ImportError:  # pragma: no cover - runtime fallback for Docker
    from src.service.context import GraphQLContext
    from src.service.datasources import MongoDBClient, RedisClient


schema = strawberry.Schema(query=Query)


def test_trade_model_validation():
    """Ensure Trade Pydantic model validates and exposes expected fields."""
    trade = TradeModel(
        id="trade-1",
        deal_id="deal-1",
        amount=1000.0,
        price=99.5,
        side="buy",
        status="filled",
        created_at="2024-01-01T00:00:00Z",
        updated_at="2024-01-01T00:00:00Z",
    )

    assert trade.id == "trade-1"
    assert trade.deal_id == "deal-1"
    assert trade.amount == 1000.0
    assert trade.price == 99.5
    assert trade.side == "buy"
    assert trade.status == "filled"


def test_generate_trades_for_deal_splits_amount_and_sets_fields():
    """Generate trades deterministically for a given deal and random seed."""
    deal = {
        "_id": "deal-1",
        "amount": 1000.0,
        "borrower": "Test Co",
        "interest_rate": 5.0,
        "term_months": 12,
    }
    rng = random.Random(42)

    trades = generate_trades_for_deal(deal, rng=rng)

    assert len(trades) >= 1
    total_amount = sum(t["amount"] for t in trades)
    assert abs(total_amount - 1000.0) < 0.01

    for trade in trades:
        assert trade["deal_id"] == "deal-1"
        assert trade["amount"] > 0
        assert 90.0 <= trade["price"] <= 110.0
        assert trade["side"] in ("buy", "sell")
        assert trade["status"] == "pending"  # Trades start as pending
        assert isinstance(trade["created_at"], str)
        assert isinstance(trade["updated_at"], str)


@pytest.mark.asyncio
async def test_trading_service_handles_add_event_and_queues_deal(monkeypatch):
    """Given an ADD event, TradingService should queue the deal for processing."""

    queue_items = []

    async def fake_update_one(cls, collection_name, filter_dict, update_dict):
        return True

    async def fake_publish(cls, stream_name, data):
        pass

    async def fake_queue_put(item):
        queue_items.append(item)

    monkeypatch.setattr(MongoDBClient, "update_one", classmethod(fake_update_one))
    monkeypatch.setattr(RedisClient, "publish", classmethod(fake_publish))

    # Initialize queue
    TradingService._deal_queue = asyncio.Queue()
    monkeypatch.setattr(TradingService._deal_queue, "put", fake_queue_put)

    # Use valid ObjectId format (24-character hex string)
    deal_payload = {
        "_id": "507f1f77bcf86cd799439011",
        "amount": 500.0,
        "borrower": "Async Test Co",
        "interest_rate": 4.0,
        "term_months": 24,
    }

    message_data = {
        "event_type": "ADD",
        "deal": json.dumps(deal_payload),
    }

    # Call the handler directly to keep test focused and deterministic
    await TradingService.handle_stream_message(message_data)

    # Verify deal was queued
    assert len(queue_items) == 1
    deal_id, deal_amount = queue_items[0]
    assert deal_id == "507f1f77bcf86cd799439011"
    assert deal_amount == 500.0


@pytest.mark.asyncio
async def test_trades_query_maps_documents_to_graphql(monkeypatch):
    """Verify that trades query maps MongoDB documents into GraphQL Trade objects."""

    # Fake MongoDB find returning one trade document
    async def fake_find(collection_name, filter_dict=None, limit=None):
        assert collection_name == "trades"
        return [
            {
                "_id": "trade-1",
                "deal_id": "deal-1",
                "amount": 500.0,
                "price": 100.0,
                "side": "buy",
                "status": "filled",
                "created_at": "2024-01-01T00:00:00Z",
                "updated_at": "2024-01-01T00:00:00Z",
            }
        ]

    # Build a context whose mongodb client is our fake
    class FakeMongoClient:
        @staticmethod
        async def find(collection_name, filter_dict=None, limit=None):
            return await fake_find(collection_name, filter_dict, limit)

    context = GraphQLContext()
    context["mongodb"] = FakeMongoClient

    query = """
    query {
        trades {
            id
            dealId
            amount
            price
            side
            status
            createdAt
            updatedAt
        }
    }
    """

    result = await schema.execute(query, context_value=context)
    assert result.errors is None
    assert result.data is not None
    assert "trades" in result.data

    trades = result.data["trades"]
    assert isinstance(trades, list)
    assert len(trades) == 1
    trade = trades[0]
    assert trade["id"] == "trade-1"
    assert trade["dealId"] == "deal-1"
    assert trade["amount"] == 500.0
    assert trade["price"] == 100.0
    assert trade["side"] == "buy"
    assert trade["status"] == "filled"


# ===== SEQUENTIAL TRADING SYSTEM TESTS =====


@pytest.mark.asyncio
async def test_incremental_trade_generation(monkeypatch):
    """Test that process_deal_incrementally generates 1-5 trades upfront."""
    
    recorded_inserts = []
    recorded_updates = []
    
    # Valid ObjectId strings for trades (max 5 needed)
    trade_ids = [
        "507f1f77bcf86cd799439012",
        "507f1f77bcf86cd799439013",
        "507f1f77bcf86cd799439014",
        "507f1f77bcf86cd799439015",
        "507f1f77bcf86cd799439016",
    ]
    
    async def fake_insert_one(cls, collection_name, data):
        if collection_name == "trades":
            recorded_inserts.append(data.copy())
            return trade_ids[len(recorded_inserts) - 1]
        return "507f1f77bcf86cd799439099"
    
    async def fake_update_one(cls, collection_name, filter_dict, update_dict):
        if collection_name == "trades":
            recorded_updates.append(update_dict.copy())
        return True
    
    async def fake_find(cls, collection_name, filter_dict=None, limit=None):
        # First call: no existing trades (fresh deal)
        # Subsequent calls: return the trades we inserted (for progress calculation)
        if collection_name == "trades":
            return [
                {**trade, "_id": trade_ids[i], "status": "filled" if i < len(recorded_updates) else "pending"}
                for i, trade in enumerate(recorded_inserts)
            ]
        return []
    
    async def fake_find_by_id(cls, collection_name, id):
        return {"_id": id, "status": "executed", "amount": 1000.0}
    
    async def fake_publish(cls, stream_name, data):
        pass
    
    # Patch all MongoDB and Redis methods
    monkeypatch.setattr(MongoDBClient, "insert_one", classmethod(fake_insert_one))
    monkeypatch.setattr(MongoDBClient, "update_one", classmethod(fake_update_one))
    monkeypatch.setattr(MongoDBClient, "find", classmethod(fake_find))
    monkeypatch.setattr(MongoDBClient, "find_by_id", classmethod(fake_find_by_id))
    monkeypatch.setattr(RedisClient, "publish", classmethod(fake_publish))
    
    # Process a $1000 deal (use valid ObjectId)
    await process_deal_incrementally("507f1f77bcf86cd799439011", 1000.0)
    
    # Verify 1-5 trades were generated
    assert 1 <= len(recorded_inserts) <= 5, f"Should generate 1-5 trades, got {len(recorded_inserts)}"
    
    # Verify each trade has correct fields
    total_amount = 0.0
    for i, trade in enumerate(recorded_inserts):
        assert trade["deal_id"] == "507f1f77bcf86cd799439011"
        assert trade["status"] == "pending"
        assert 90.0 <= trade["price"] <= 110.0
        assert trade["side"] in ["buy", "sell"]
        total_amount += trade["amount"]
    
    # Verify total matches deal amount exactly (generate_trades_for_deal ensures this)
    assert abs(total_amount - 1000.0) < 0.01, f"Total trades {total_amount} should equal deal amount 1000.0"
    
    # Verify all trades were marked as filled
    assert len(recorded_updates) == len(recorded_inserts), "All trades should be updated to filled"


@pytest.mark.asyncio
async def test_last_trade_adjustment(monkeypatch):
    """Test that trade amounts sum exactly to deal amount with no rounding errors."""
    
    recorded_inserts = []
    
    # Valid ObjectId strings for trades (max 5 needed)
    trade_ids = [
        "507f1f77bcf86cd799439012",
        "507f1f77bcf86cd799439013",
        "507f1f77bcf86cd799439014",
        "507f1f77bcf86cd799439015",
        "507f1f77bcf86cd799439016",
    ]
    
    async def fake_insert_one(cls, collection_name, data):
        if collection_name == "trades":
            recorded_inserts.append(data.copy())
            return trade_ids[len(recorded_inserts) - 1]
        return "507f1f77bcf86cd799439099"
    
    async def fake_update_one(cls, collection_name, filter_dict, update_dict):
        return True
    
    async def fake_find(cls, collection_name, filter_dict=None, limit=None):
        # Return inserted trades for progress calculation
        if collection_name == "trades":
            return [
                {**trade, "_id": trade_ids[i], "status": "filled"}
                for i, trade in enumerate(recorded_inserts)
            ]
        return []
    
    async def fake_find_by_id(cls, collection_name, id):
        return {"_id": id, "status": "executed", "amount": 1000.0}
    
    async def fake_publish(cls, stream_name, data):
        pass
    
    monkeypatch.setattr(MongoDBClient, "insert_one", classmethod(fake_insert_one))
    monkeypatch.setattr(MongoDBClient, "update_one", classmethod(fake_update_one))
    monkeypatch.setattr(MongoDBClient, "find", classmethod(fake_find))
    monkeypatch.setattr(MongoDBClient, "find_by_id", classmethod(fake_find_by_id))
    monkeypatch.setattr(RedisClient, "publish", classmethod(fake_publish))
    
    await process_deal_incrementally("507f1f77bcf86cd799439011", 1000.0)
    
    # Calculate total amount
    total_amount = sum(t["amount"] for t in recorded_inserts)
    
    # Verify exact match (no rounding errors) - generate_trades_for_deal ensures this
    assert total_amount == 1000.0, f"Total {total_amount} must exactly equal 1000.0"


@pytest.mark.asyncio
async def test_trade_timing(monkeypatch):
    """Test that trades are created upfront, then filled sequentially with 0.5-1.0s delays."""
    
    recorded_inserts = []
    update_times = []
    insert_time = None
    
    # Valid ObjectId strings for trades (max 5 needed)
    trade_ids = [
        "507f1f77bcf86cd799439012",
        "507f1f77bcf86cd799439013",
        "507f1f77bcf86cd799439014",
        "507f1f77bcf86cd799439015",
        "507f1f77bcf86cd799439016",
    ]
    
    async def fake_insert_one(cls, collection_name, data):
        nonlocal insert_time
        if collection_name == "trades":
            if insert_time is None:
                insert_time = time.time()
            recorded_inserts.append(data.copy())
            return trade_ids[len(recorded_inserts) - 1]
        return "507f1f77bcf86cd799439099"
    
    async def fake_update_one(cls, collection_name, filter_dict, update_dict):
        if collection_name == "trades" and update_dict.get("status") == "filled":
            # Record time when trade is filled
            update_times.append(time.time())
        return True
    
    async def fake_find(cls, collection_name, filter_dict=None, limit=None):
        # Return inserted trades for progress calculation
        if collection_name == "trades":
            return [
                {**trade, "_id": trade_ids[i], "status": "filled" if i < len(update_times) else "pending"}
                for i, trade in enumerate(recorded_inserts)
            ]
        return []
    
    async def fake_find_by_id(cls, collection_name, id):
        return {"_id": id, "status": "executed", "amount": 1000.0}
    
    async def fake_publish(cls, stream_name, data):
        pass
    
    monkeypatch.setattr(MongoDBClient, "insert_one", classmethod(fake_insert_one))
    monkeypatch.setattr(MongoDBClient, "update_one", classmethod(fake_update_one))
    monkeypatch.setattr(MongoDBClient, "find", classmethod(fake_find))
    monkeypatch.setattr(MongoDBClient, "find_by_id", classmethod(fake_find_by_id))
    monkeypatch.setattr(RedisClient, "publish", classmethod(fake_publish))
    
    start_time = time.time()
    await process_deal_incrementally("507f1f77bcf86cd799439011", 1000.0)
    total_time = time.time() - start_time
    
    # Verify trades were created
    assert 1 <= len(recorded_inserts) <= 5, "Should create 1-5 trades"
    assert len(update_times) == len(recorded_inserts), "All trades should be updated to filled"
    
    # Verify all inserts happened quickly at the start (batch creation)
    # First update should be after first insert + delay
    first_update_delay = update_times[0] - insert_time
    assert 0.45 <= first_update_delay <= 1.05, f"First update delay {first_update_delay:.2f}s should be 0.5-1.0s"
    
    # Verify sequential filling (each update is ~0.5-1.0s after previous)
    for i in range(1, len(update_times)):
        delay_between_updates = update_times[i] - update_times[i-1]
        assert 0.45 <= delay_between_updates <= 1.05, f"Update {i} delay {delay_between_updates:.2f}s should be 0.5-1.0s"
    
    # Verify total time is reasonable (at least num_trades * 0.5 seconds)
    min_expected_time = len(recorded_inserts) * 0.45
    assert total_time >= min_expected_time, f"Total time {total_time:.2f}s should be >= {min_expected_time:.2f}s"


@pytest.mark.asyncio
async def test_restart_recovery(monkeypatch):
    """Test that process_deal_incrementally resumes from existing pending trades."""
    
    recorded_inserts = []
    recorded_updates = []
    
    # Valid ObjectId strings for trades  
    trade_ids = [
        "507f1f77bcf86cd799439015",
        "507f1f77bcf86cd799439016",
        "507f1f77bcf86cd799439017",
        "507f1f77bcf86cd799439018",
        "507f1f77bcf86cd799439019",
    ]
    
    # Simulate pre-existing trades: 2 filled, 2 pending
    existing_trades = [
        {"_id": "507f1f77bcf86cd799439012", "deal_id": "507f1f77bcf86cd799439011", "amount": 300.0, "price": 98.5, "side": "buy", "status": "filled"},
        {"_id": "507f1f77bcf86cd799439013", "deal_id": "507f1f77bcf86cd799439011", "amount": 250.0, "price": 101.2, "side": "sell", "status": "filled"},
        {"_id": "507f1f77bcf86cd799439014", "deal_id": "507f1f77bcf86cd799439011", "amount": 200.0, "price": 99.8, "side": "buy", "status": "pending"},
        {"_id": "507f1f77bcf86cd799439015", "deal_id": "507f1f77bcf86cd799439011", "amount": 250.0, "price": 100.1, "side": "sell", "status": "pending"},
    ]
    
    async def fake_insert_one(cls, collection_name, data):
        if collection_name == "trades":
            recorded_inserts.append(data.copy())
            return trade_ids[len(recorded_inserts) - 1]
        return "507f1f77bcf86cd799439099"
    
    async def fake_update_one(cls, collection_name, filter_dict, update_dict):
        if collection_name == "trades" and update_dict.get("status") == "filled":
            recorded_updates.append(filter_dict.copy())
        return True
    
    async def fake_find(cls, collection_name, filter_dict=None, limit=None):
        # Return existing trades (some filled, some pending)
        if collection_name == "trades":
            # Update status for trades that have been filled in this run
            result = []
            for trade in existing_trades:
                updated_trade = trade.copy()
                # Check if this trade was updated to filled
                if any(str(u.get("_id")) == str(trade["_id"]) for u in recorded_updates):
                    updated_trade["status"] = "filled"
                result.append(updated_trade)
            return result
        return []
    
    async def fake_find_by_id(cls, collection_name, id):
        return {"_id": id, "status": "executed", "amount": 1000.0}
    
    async def fake_publish(cls, stream_name, data):
        pass
    
    monkeypatch.setattr(MongoDBClient, "insert_one", classmethod(fake_insert_one))
    monkeypatch.setattr(MongoDBClient, "update_one", classmethod(fake_update_one))
    monkeypatch.setattr(MongoDBClient, "find", classmethod(fake_find))
    monkeypatch.setattr(MongoDBClient, "find_by_id", classmethod(fake_find_by_id))
    monkeypatch.setattr(RedisClient, "publish", classmethod(fake_publish))
    
    # Process deal that already has trades (2 filled, 2 pending)
    await process_deal_incrementally("507f1f77bcf86cd799439011", 1000.0)
    
    # Should NOT insert new trades (trades already exist)
    assert len(recorded_inserts) == 0, "Should not insert new trades when trades already exist"
    
    # Should update the 2 pending trades to filled
    assert len(recorded_updates) == 2, f"Should update 2 pending trades to filled, got {len(recorded_updates)}"


@pytest.mark.asyncio
async def test_deal_queue_processing(monkeypatch):
    """Test that handle_stream_message adds deals to queue."""
    
    queue_items = []
    
    async def fake_update_one(cls, collection_name, filter_dict, update_dict):
        return True
    
    async def fake_publish(cls, stream_name, data):
        pass
    
    # Mock the queue.put method
    async def fake_queue_put(item):
        queue_items.append(item)
    
    monkeypatch.setattr(MongoDBClient, "update_one", classmethod(fake_update_one))
    monkeypatch.setattr(RedisClient, "publish", classmethod(fake_publish))
    
    # Initialize queue
    TradingService._deal_queue = asyncio.Queue()
    
    # Patch the queue's put method
    monkeypatch.setattr(TradingService._deal_queue, "put", fake_queue_put)
    
    # Create event with valid ObjectId
    deal_payload = {
        "_id": "507f1f77bcf86cd799439020",
        "amount": 5000.0,
        "borrower": "Test Co",
        "interest_rate": 4.5,
        "term_months": 36,
    }
    
    message_data = {
        "event_type": "ADD",
        "deal": json.dumps(deal_payload),
    }
    
    # Handle the event
    await TradingService.handle_stream_message(message_data)
    
    # Verify deal was added to queue
    assert len(queue_items) == 1, "Deal should be added to queue"
    deal_id, deal_amount = queue_items[0]
    assert deal_id == "507f1f77bcf86cd799439020"
    assert deal_amount == 5000.0


@pytest.mark.asyncio
async def test_idempotency_skips_executed_deals(monkeypatch):
    """Test that check_idempotency skips already executed deals."""
    
    async def fake_find_by_id(cls, collection_name, id):
        if id == "deal-executed":
            return {"_id": id, "status": "executed", "amount": 1000.0}
        elif id == "deal-pending":
            return {"_id": id, "status": "pending", "amount": 1000.0}
        else:
            return {"_id": id, "status": "", "amount": 1000.0}
    
    monkeypatch.setattr(MongoDBClient, "find_by_id", classmethod(fake_find_by_id))
    
    # Test executed deal (should skip)
    executed_event = {
        "event_type": "ADD",
        "deal": json.dumps({"_id": "deal-executed", "amount": 1000.0})
    }
    should_skip = await TradingService.check_idempotency(executed_event)
    assert should_skip is True, "Should skip executed deal"
    
    # Test pending deal (should process - restart recovery)
    pending_event = {
        "event_type": "ADD",
        "deal": json.dumps({"_id": "deal-pending", "amount": 1000.0})
    }
    should_skip = await TradingService.check_idempotency(pending_event)
    assert should_skip is False, "Should process pending deal (restart recovery)"
    
    # Test new deal (should process)
    new_event = {
        "event_type": "ADD",
        "deal": json.dumps({"_id": "deal-new", "amount": 1000.0})
    }
    should_skip = await TradingService.check_idempotency(new_event)
    assert should_skip is False, "Should process new deal"


@pytest.mark.asyncio
async def test_concurrent_deal_processing(monkeypatch):
    """Test that multiple deals are processed concurrently, not sequentially.
    
    This test verifies that when multiple deals are queued, they are processed
    in parallel. With 1-5 trades per deal, each deal processes faster than before.
    If processed concurrently, multiple deals execute in parallel.
    """
    
    recorded_inserts = []
    recorded_updates = {}
    
    async def fake_insert_one(cls, collection_name, data):
        if collection_name == "trades":
            recorded_inserts.append(data.copy())
            # Generate unique IDs based on deal_id and insert count
            return f"trade-{data.get('deal_id', 'unknown')}-{len(recorded_inserts)}"
        return "id"
    
    async def fake_update_one(cls, collection_name, filter_dict, update_dict):
        if collection_name == "trades" and update_dict.get("status") == "filled":
            trade_id = str(filter_dict.get("_id", ""))
            recorded_updates[trade_id] = True
        return True
    
    async def fake_find(cls, collection_name, filter_dict=None, limit=None):
        # Return trades for the specific deal being queried
        if collection_name == "trades" and filter_dict:
            deal_id = filter_dict.get("deal_id")
            matching_trades = [
                trade for trade in recorded_inserts 
                if trade.get("deal_id") == deal_id
            ]
            # Return trades with correct status based on whether they've been updated
            result = []
            for i, trade in enumerate(matching_trades):
                trade_id = f"trade-{deal_id}-{i+1}"
                result.append({
                    **trade,
                    "_id": trade_id,
                    "status": "filled" if trade_id in recorded_updates else "pending"
                })
            return result
        return []
    
    async def fake_find_by_id(cls, collection_name, id):
        return {"_id": id, "status": "executed", "amount": 100.0}
    
    async def fake_publish(cls, stream_name, data):
        pass
    
    # Patch all MongoDB and Redis methods
    monkeypatch.setattr(MongoDBClient, "insert_one", classmethod(fake_insert_one))
    monkeypatch.setattr(MongoDBClient, "update_one", classmethod(fake_update_one))
    monkeypatch.setattr(MongoDBClient, "find", classmethod(fake_find))
    monkeypatch.setattr(MongoDBClient, "find_by_id", classmethod(fake_find_by_id))
    monkeypatch.setattr(RedisClient, "publish", classmethod(fake_publish))
    
    # Create three deals with valid ObjectIds
    # Each deal generates 1-5 trades, takes 0.5-5.0 seconds to complete
    deals = [
        ("507f1f77bcf86cd799439020", 100.0),
        ("507f1f77bcf86cd799439021", 100.0),
        ("507f1f77bcf86cd799439022", 100.0),
    ]
    
    # Initialize TradingService queue and tracking
    TradingService._deal_queue = asyncio.Queue()
    TradingService._running_tasks = set()
    
    # Queue all deals
    for deal_id, amount in deals:
        await TradingService._deal_queue.put((deal_id, amount))
    
    # Start processing deals concurrently
    start_time = time.time()
    
    # Process all deals by manually running the loop logic
    tasks = []
    for _ in range(len(deals)):
        deal_id, deal_amount = await TradingService._deal_queue.get()
        task = asyncio.create_task(TradingService._process_deal_task(deal_id, deal_amount))
        tasks.append(task)
        TradingService._deal_queue.task_done()
    
    # Wait for all deals to complete
    await asyncio.gather(*tasks)
    
    total_time = time.time() - start_time
    
    # With 1-5 trades per deal and 0.5-1.0s per trade:
    # - Each deal takes 0.5-5.0 seconds
    # - Sequential would take sum: potentially 1.5-15 seconds
    # - Concurrent should take max: roughly 0.5-5.0 seconds
    
    print(f"Total processing time for 3 deals: {total_time:.2f}s")
    
    # Verify concurrent behavior: should complete much faster than sequential sum
    # Allow generous margin since timing is variable (1-5 trades per deal)
    assert total_time < 7.0, f"Concurrent processing should complete in < 7s, took {total_time:.2f}s"
    
    # Also verify it wasn't instant (sanity check that work was actually done)
    assert total_time > 0.4, f"Processing should take some time, took {total_time:.2f}s"
    
    # Verify trades were generated for all deals
    deal_ids_with_trades = set(trade["deal_id"] for trade in recorded_inserts)
    assert len(deal_ids_with_trades) == 3, "Should have generated trades for all 3 deals"

