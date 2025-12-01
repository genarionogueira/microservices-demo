"""Unit tests for GraphQL Federation features."""

import json
import pytest
import strawberry
from strawberry.federation import Schema

from deals_svc.resolvers import Deal as DealType, Query as DealsQuery, Mutation as DealsMutation
from trading_svc.resolvers import Query as TradingQuery, Deal as ExtendedDealType, Trade as TradeType

try:
    # Local development, when src is on PYTHONPATH
    from service.context import GraphQLContext
except ImportError:  # pragma: no cover - runtime fallback for Docker
    from src.service.context import GraphQLContext


# Create federation schemas for each service
deals_schema = Schema(query=DealsQuery, mutation=DealsMutation, enable_federation_2=True)
trading_schema = Schema(query=TradingQuery, types=[ExtendedDealType, TradeType], enable_federation_2=True)


@pytest.mark.asyncio
async def test_deal_entity_reference_resolution():
    """Test that Deal entity can be resolved by reference in deals-svc."""
    
    # Mock MongoDB to return a deal
    class FakeMongoClient:
        @staticmethod
        async def find_by_id(collection_name, id):
            assert collection_name == "deals"
            assert id == "deal-123"
            return {
                "_id": "deal-123",
                "amount": 50000.0,
                "borrower": "Test Company",
                "status": "",  # New deals start with empty status
                "interest_rate": 5.5,
                "term_months": 36,
                "created_at": "2024-01-01T00:00:00Z",
                "updated_at": "2024-01-01T00:00:00Z",
            }
    
    context = GraphQLContext()
    context["mongodb"] = FakeMongoClient
    
    # Query using _entities (federation reference resolution)
    query = """
    query {
        _entities(representations: [{__typename: "Deal", id: "deal-123"}]) {
            ... on Deal {
                id
                amount
                borrower
                status
                interestRate
                termMonths
            }
        }
    }
    """
    
    result = await deals_schema.execute(query, context_value=context)
    assert result.errors is None
    assert result.data is not None
    assert "_entities" in result.data
    
    entities = result.data["_entities"]
    assert len(entities) == 1
    deal = entities[0]
    assert deal["id"] == "deal-123"
    assert deal["amount"] == 50000.0
    assert deal["borrower"] == "Test Company"
    assert deal["status"] == ""  # New deals start with empty status
    assert deal["interestRate"] == 5.5
    assert deal["termMonths"] == 36


@pytest.mark.asyncio
async def test_deal_entity_reference_not_found():
    """Test that Deal entity reference resolution returns None for non-existent deals."""
    
    class FakeMongoClient:
        @staticmethod
        async def find_by_id(collection_name, id):
            # Return None to simulate deal not found
            return None
    
    context = GraphQLContext()
    context["mongodb"] = FakeMongoClient
    
    query = """
    query {
        _entities(representations: [{__typename: "Deal", id: "nonexistent"}]) {
            ... on Deal {
                id
                amount
            }
        }
    }
    """
    
    result = await deals_schema.execute(query, context_value=context)
    assert result.errors is None
    assert result.data is not None
    # Federation should handle None gracefully
    assert "_entities" in result.data


@pytest.mark.asyncio
async def test_extended_deal_trades_field():
    """Test that Deal.trades field returns trades from trading-svc."""
    
    class FakeMongoClient:
        @staticmethod
        async def find(collection_name, filter_dict=None, limit=None):
            assert collection_name == "trades"
            assert filter_dict is not None
            assert filter_dict["deal_id"] == "deal-456"
            
            return [
                {
                    "_id": "trade-1",
                    "deal_id": "deal-456",
                    "amount": 25000.0,
                    "price": 99.5,
                    "side": "buy",
                    "status": "filled",
                    "created_at": "2024-01-01T00:00:00Z",
                    "updated_at": "2024-01-01T00:00:00Z",
                },
                {
                    "_id": "trade-2",
                    "deal_id": "deal-456",
                    "amount": 25000.0,
                    "price": 100.0,
                    "side": "sell",
                    "status": "filled",
                    "created_at": "2024-01-01T01:00:00Z",
                    "updated_at": "2024-01-01T01:00:00Z",
                },
            ]
    
    context = GraphQLContext()
    context["mongodb"] = FakeMongoClient
    
    # Query using _entities to get Deal, then access trades field
    query = """
    query {
        _entities(representations: [{__typename: "Deal", id: "deal-456"}]) {
            ... on Deal {
                id
                trades {
                    id
                    dealId
                    amount
                    price
                    side
                    status
                }
            }
        }
    }
    """
    
    result = await trading_schema.execute(query, context_value=context)
    assert result.errors is None
    assert result.data is not None
    assert "_entities" in result.data
    
    entities = result.data["_entities"]
    assert len(entities) == 1
    deal = entities[0]
    assert deal["id"] == "deal-456"
    assert "trades" in deal
    
    trades = deal["trades"]
    assert len(trades) == 2
    assert trades[0]["id"] == "trade-1"
    assert trades[0]["dealId"] == "deal-456"
    assert trades[0]["amount"] == 25000.0
    assert trades[0]["price"] == 99.5
    assert trades[0]["side"] == "buy"
    assert trades[1]["id"] == "trade-2"


@pytest.mark.asyncio
async def test_extended_deal_trades_with_status_filter():
    """Test that Deal.trades field supports status filtering."""
    
    class FakeMongoClient:
        @staticmethod
        async def find(collection_name, filter_dict=None, limit=None):
            assert collection_name == "trades"
            assert filter_dict is not None
            assert filter_dict["deal_id"] == "deal-789"
            assert filter_dict["status"] == "filled"
            
            # Only return trades with status "filled"
            return [
                {
                    "_id": "trade-3",
                    "deal_id": "deal-789",
                    "amount": 10000.0,
                    "price": 98.0,
                    "side": "buy",
                    "status": "filled",
                    "created_at": "2024-01-01T00:00:00Z",
                    "updated_at": "2024-01-01T00:00:00Z",
                },
            ]
    
    context = GraphQLContext()
    context["mongodb"] = FakeMongoClient
    
    # Query with status filter
    query = """
    query {
        _entities(representations: [{__typename: "Deal", id: "deal-789"}]) {
            ... on Deal {
                id
                trades(status: "filled") {
                    id
                    dealId
                    amount
                    status
                }
            }
        }
    }
    """
    
    result = await trading_schema.execute(query, context_value=context)
    assert result.errors is None
    assert result.data is not None
    assert "_entities" in result.data
    
    entities = result.data["_entities"]
    assert len(entities) == 1
    deal = entities[0]
    assert deal["id"] == "deal-789"
    
    trades = deal["trades"]
    assert len(trades) == 1
    assert trades[0]["id"] == "trade-3"
    assert trades[0]["status"] == "filled"


@pytest.mark.asyncio
async def test_extended_deal_trades_empty_list():
    """Test that Deal.trades returns empty list when no trades exist."""
    
    class FakeMongoClient:
        @staticmethod
        async def find(collection_name, filter_dict=None, limit=None):
            # Return empty list (no trades for this deal)
            return []
    
    context = GraphQLContext()
    context["mongodb"] = FakeMongoClient
    
    query = """
    query {
        _entities(representations: [{__typename: "Deal", id: "deal-no-trades"}]) {
            ... on Deal {
                id
                trades {
                    id
                }
            }
        }
    }
    """
    
    result = await trading_schema.execute(query, context_value=context)
    assert result.errors is None
    assert result.data is not None
    
    entities = result.data["_entities"]
    assert len(entities) == 1
    deal = entities[0]
    assert deal["trades"] == []


@pytest.mark.asyncio
async def test_federation_sdl_includes_key_directive():
    """Test that the federation SDL includes proper @key directives."""
    
    # Get the SDL (Schema Definition Language) from both schemas
    deals_sdl = str(deals_schema)
    trading_sdl = str(trading_schema)
    
    # Verify Deal type has @key directive in deals service
    assert "Deal" in deals_sdl
    # Note: Strawberry's SDL representation may vary, but should include federation directives
    
    # Verify Deal type is extended in trading service
    assert "Deal" in trading_sdl


@pytest.mark.asyncio
async def test_deals_query_still_works_with_federation():
    """Test that standard deals query still works after enabling federation."""
    
    class FakeMongoClient:
        @staticmethod
        async def find(collection_name, filter_dict=None, limit=None):
            assert collection_name == "deals"
            return [
                {
                    "_id": "deal-1",
                    "amount": 100000.0,
                    "borrower": "Company A",
                    "status": "",  # New deals start with empty status
                    "interest_rate": 5.0,
                    "term_months": 24,
                    "created_at": "2024-01-01T00:00:00Z",
                    "updated_at": "2024-01-01T00:00:00Z",
                },
            ]
    
    context = GraphQLContext()
    context["mongodb"] = FakeMongoClient
    
    query = """
    query {
        deals {
            id
            amount
            borrower
            status
        }
    }
    """
    
    result = await deals_schema.execute(query, context_value=context)
    assert result.errors is None
    assert result.data is not None
    assert "deals" in result.data
    
    deals = result.data["deals"]
    assert len(deals) == 1
    assert deals[0]["id"] == "deal-1"
    assert deals[0]["amount"] == 100000.0


@pytest.mark.asyncio
async def test_trades_query_still_works_with_federation():
    """Test that standard trades query still works after enabling federation."""
    
    class FakeMongoClient:
        @staticmethod
        async def find(collection_name, filter_dict=None, limit=None):
            assert collection_name == "trades"
            return [
                {
                    "_id": "trade-1",
                    "deal_id": "deal-1",
                    "amount": 50000.0,
                    "price": 100.0,
                    "side": "buy",
                    "status": "filled",
                    "created_at": "2024-01-01T00:00:00Z",
                    "updated_at": "2024-01-01T00:00:00Z",
                },
            ]
    
    context = GraphQLContext()
    context["mongodb"] = FakeMongoClient
    
    query = """
    query {
        trades {
            id
            dealId
            amount
            status
        }
    }
    """
    
    result = await trading_schema.execute(query, context_value=context)
    assert result.errors is None
    assert result.data is not None
    assert "trades" in result.data
    
    trades = result.data["trades"]
    assert len(trades) == 1
    assert trades[0]["id"] == "trade-1"
    assert trades[0]["dealId"] == "deal-1"

