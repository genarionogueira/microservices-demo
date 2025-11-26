import json
import random

import pytest
import strawberry

from trading_svc.models import Trade as TradeModel
from trading_svc.resolvers import Query
from trading_svc.engine import TradingService, generate_trades_for_deal

try:
    # Local development, when src is on PYTHONPATH
    from service.context import GraphQLContext
    from service.datasources import MongoDBClient
except ImportError:  # pragma: no cover - runtime fallback for Docker
    from src.service.context import GraphQLContext
    from src.service.datasources import MongoDBClient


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
        assert trade["status"] == "filled"
        assert isinstance(trade["created_at"], str)
        assert isinstance(trade["updated_at"], str)


@pytest.mark.asyncio
async def test_trading_service_handles_add_event_and_inserts_trades(monkeypatch):
    """Given an ADD event, TradingService should insert one or more trades."""

    recorded_inserts = []

    async def fake_insert_one(collection_name, data):
        assert collection_name == "trades"
        recorded_inserts.append(data)
        return "trade-id"

    monkeypatch.setattr(MongoDBClient, "insert_one", classmethod(lambda cls, collection_name, data: fake_insert_one(collection_name, data)))  # type: ignore[arg-type]

    deal_payload = {
        "_id": "deal-xyz",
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

    assert len(recorded_inserts) >= 1
    total_amount = sum(t["amount"] for t in recorded_inserts)
    assert abs(total_amount - 500.0) < 0.01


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

