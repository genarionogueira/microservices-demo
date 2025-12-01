import asyncio
import json

import pytest
import strawberry
from strawberry.federation import Schema

from deals_svc.resolvers import Query, Mutation, Subscription

try:
    # Local development, when src is on PYTHONPATH
    from service.context import GraphQLContext
    from service.datasources import RedisClient
except ImportError:  # pragma: no cover - runtime fallback for Docker
    from src.service.context import GraphQLContext
    from src.service.datasources import RedisClient


schema = Schema(
    query=Query,
    mutation=Mutation,
    subscription=Subscription,
    enable_federation_2=True,
)


@pytest.mark.asyncio
async def test_deals_query():
    """Test deals query via GraphQL schema."""
    query = """
    query {
        deals {
            id
            amount
            borrower
            status
            interestRate
            termMonths
            createdAt
            updatedAt
        }
    }
    """
    result = await schema.execute(query, context_value=GraphQLContext())
    assert result.errors is None
    assert result.data is not None
    assert "deals" in result.data
    assert isinstance(result.data["deals"], list)


@pytest.mark.asyncio
async def test_add_deal_mutation():
    """Test addDeal mutation via GraphQL schema."""
    mutation = """
    mutation {
        addDeal(
            amount: 100000.0
            borrower: "Test Company"
            interestRate: 5.5
            termMonths: 36
        ) {
            id
            amount
            borrower
            status
            interestRate
            termMonths
        }
    }
    """
    result = await schema.execute(mutation, context_value=GraphQLContext())
    assert result.errors is None
    assert result.data is not None
    assert "addDeal" in result.data
    deal = result.data["addDeal"]
    assert deal["amount"] == 100000.0
    assert deal["borrower"] == "Test Company"
    assert deal["status"] == ""  # New deals start with empty status
    assert deal["interestRate"] == 5.5
    assert deal["termMonths"] == 36
    assert "id" in deal


@pytest.mark.asyncio
async def test_delete_deal_mutation():
    """Test deleteDeal mutation via GraphQL schema."""
    # First, add a deal to delete
    mutation_add = """
    mutation {
        addDeal(
            amount: 50000.0
            borrower: "Delete Test Company"
            interestRate: 6.0
            termMonths: 24
        ) {
            id
        }
    }
    """
    result_add = await schema.execute(mutation_add, context_value=GraphQLContext())
    assert result_add.errors is None
    assert result_add.data is not None
    deal_id = result_add.data["addDeal"]["id"]

    # Now delete it
    mutation_delete = f"""
    mutation {{
        deleteDeal(id: "{deal_id}")
    }}
    """
    result_delete = await schema.execute(mutation_delete, context_value=GraphQLContext())
    assert result_delete.errors is None
    assert result_delete.data is not None
    assert "deleteDeal" in result_delete.data
    assert result_delete.data["deleteDeal"] is True


@pytest.mark.asyncio
async def test_redis_subscribe_stream_yields_messages(monkeypatch):
    """Ensure RedisClient.subscribe_stream yields messages from the stream."""

    class FakeRedisClient:
        def __init__(self):
            self.calls = []

        async def xread(self, streams, count: int = 10, block: int = 1000):
            self.calls.append((streams, count, block))
            # Simulate a single batch of two messages, then no more
            if len(self.calls) == 1:
                return [
                    (
                        "deals:stream",
                        [
                            ("1-0", {"event_type": "ADD", "payload": "first"}),
                            ("2-0", {"event_type": "ADD", "payload": "second"}),
                        ],
                    )
                ]
            return []

    fake_client = FakeRedisClient()

    async def fake_get_client(cls):
        return fake_client

    # Patch get_client so subscribe_stream uses the fake client
    monkeypatch.setattr(RedisClient, "get_client", classmethod(fake_get_client))

    results = []

    async def collect():
        async for message_id, message_data in RedisClient.subscribe_stream(
            stream_name="deals:stream",
            start_id="0-0",
            block_ms=0,
            count=10,
        ):
            results.append((message_id, message_data))
            if len(results) >= 2:
                break

    await collect()

    # We should have received the two messages from the fake client
    assert [mid for mid, _ in results] == ["1-0", "2-0"]
    # The first call should have used the provided start_id
    assert fake_client.calls[0][0] == {"deals:stream": "0-0"}


@pytest.mark.asyncio
async def test_deal_updates_subscription_from_id_exclusive(monkeypatch):
    """
    Ensure dealUpdates respects fromId semantics (exclusive) and maps payloads correctly.
    """

    # Prepare a fake stream message with a valid deal payload
    now = "2024-01-01T00:00:00Z"
    deal_payload = {
        "_id": "deal-2",
        "amount": 123000.0,
        "borrower": "Replay Test Co",
        "status": "",  # New deals start with empty status
        "interest_rate": 5.5,
        "term_months": 24,
        "created_at": now,
        "updated_at": now,
    }

    async def fake_subscribe_stream(cls, stream_name, start_id="$", block_ms=1000, count=10):
        assert stream_name == "deals:stream"
        # fromId is exclusive, so we expect to start *after* "1-0"
        assert start_id == "1-0"
        yield "2-0", {
            "event_type": "ADD",
            "deal": json.dumps(deal_payload),
        }

    monkeypatch.setattr(RedisClient, "subscribe_stream", classmethod(fake_subscribe_stream))

    subscription_query = """
    subscription {
        dealUpdates(fromId: "1-0") {
            eventType
            deal {
                id
                amount
                borrower
                status
                interestRate
                termMonths
                createdAt
                updatedAt
            }
        }
    }
    """

    results = []

    async for execution_result in await schema.subscribe(
        subscription_query,
        context_value=GraphQLContext(),
    ):
        assert execution_result.errors is None
        assert execution_result.data is not None
        results.append(execution_result.data["dealUpdates"])
        # We only need a single event for this test
        break

    assert len(results) == 1
    event = results[0]
    assert event["eventType"] == "ADD"
    deal = event["deal"]
    assert deal["id"] == "deal-2"
    assert deal["amount"] == 123000.0
    assert deal["borrower"] == "Replay Test Co"


@pytest.mark.asyncio
async def test_deal_updates_subscription_replays_multiple_events(monkeypatch):
    """
    Ensure dealUpdates can replay multiple historical events when fromId points
    before them in the stream.
    """

    now = "2024-01-01T00:00:00Z"
    first_payload = {
        "_id": "deal-1",
        "amount": 111000.0,
        "borrower": "Replay One",
        "status": "",  # New deals start with empty status
        "interest_rate": 4.5,
        "term_months": 12,
        "created_at": now,
        "updated_at": now,
    }
    second_payload = {
        "_id": "deal-2",
        "amount": 222000.0,
        "borrower": "Replay Two",
        "status": "",  # New deals start with empty status
        "interest_rate": 6.0,
        "term_months": 36,
        "created_at": now,
        "updated_at": now,
    }

    events = [
        ("1-0", {"event_type": "ADD", "deal": json.dumps(first_payload)}),
        ("2-0", {"event_type": "ADD", "deal": json.dumps(second_payload)}),
    ]

    async def fake_subscribe_stream(cls, stream_name, start_id="$", block_ms=1000, count=10):
        assert stream_name == "deals:stream"
        # We simulate that fromId is before both events, so both are replayed
        assert start_id == "0-0"
        for message_id, message_data in events:
            yield message_id, message_data

    monkeypatch.setattr(RedisClient, "subscribe_stream", classmethod(fake_subscribe_stream))

    subscription_query = """
    subscription {
        dealUpdates(fromId: "0-0") {
            eventType
            deal {
                id
                amount
                borrower
                status
                interestRate
                termMonths
                createdAt
                updatedAt
            }
        }
    }
    """

    results = []

    async for execution_result in await schema.subscribe(
        subscription_query,
        context_value=GraphQLContext(),
    ):
        assert execution_result.errors is None
        assert execution_result.data is not None
        results.append(execution_result.data["dealUpdates"])
        if len(results) >= 2:
            break

    assert len(results) == 2
    ids = [event["deal"]["id"] for event in results]
    assert ids == ["deal-1", "deal-2"]
