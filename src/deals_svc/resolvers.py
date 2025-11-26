"""GraphQL resolvers for the deals service."""

import json
from datetime import datetime
from typing import AsyncGenerator, List, Optional

import strawberry
from strawberry.types import Info

try:
    # Local development, when src is on PYTHONPATH
    from service.context import GraphQLContext
    from service.datasources import MongoDBClient
except ImportError:  # pragma: no cover - runtime fallback for Docker
    # Docker/runtime environment, where we import via the src package
    from src.service.context import GraphQLContext
    from src.service.datasources import MongoDBClient

from .models import Deal as DealModel, DealEvent as DealEventModel


@strawberry.federation.type(keys=["id"])
class Deal:
    """Deal type representing a potential loan."""

    id: str
    amount: float
    borrower: str
    status: str
    interest_rate: float
    term_months: int
    created_at: str
    updated_at: str

    @classmethod
    async def resolve_reference(cls, id: str, info: Info[GraphQLContext, None]) -> Optional["Deal"]:
        """Resolve Deal entity by reference for federation."""
        context = info.context
        try:
            mongodb_client = context["mongodb"]
            deal_data = await mongodb_client.find_by_id("deals", id)
            
            if not deal_data:
                return None
            
            # Map MongoDB document to Pydantic model for validation
            deal_dict = {
                "id": deal_data.get("_id", ""),
                "amount": deal_data.get("amount", 0.0),
                "borrower": deal_data.get("borrower", ""),
                "status": deal_data.get("status", "pending"),
                "interest_rate": deal_data.get("interest_rate", 0.0),
                "term_months": deal_data.get("term_months", 0),
                "created_at": deal_data.get("created_at", ""),
                "updated_at": deal_data.get("updated_at", ""),
            }
            # Validate using Pydantic domain model
            deal_model = DealModel.model_validate(deal_dict)
            # Convert to GraphQL type
            return cls(**deal_model.model_dump())
        except Exception as e:
            print(f"Error resolving deal reference: {e}")
            return None


@strawberry.type
class DealEvent:
    """Deal event type for subscriptions."""

    event_type: str
    deal: Deal


@strawberry.type
class Query:
    @strawberry.field
    async def deals(self, info: Info[GraphQLContext, None]) -> List[Deal]:
        """Query all deals from the database."""
        context = info.context
        try:
            # Context is provided by the framework as a dict-like object
            mongodb_client = context["mongodb"]
            deals_data = await mongodb_client.find("deals")
            deals = []
            for deal_data in deals_data:
                # Map MongoDB document to Pydantic model for validation
                deal_dict = {
                    "id": deal_data.get("_id", ""),
                    "amount": deal_data.get("amount", 0.0),
                    "borrower": deal_data.get("borrower", ""),
                    "status": deal_data.get("status", "pending"),
                    "interest_rate": deal_data.get("interest_rate", 0.0),
                    "term_months": deal_data.get("term_months", 0),
                    "created_at": deal_data.get("created_at", ""),
                    "updated_at": deal_data.get("updated_at", ""),
                }
                # Validate using Pydantic domain model
                deal_model = DealModel.model_validate(deal_dict)
                # Convert to GraphQL type
                deals.append(Deal(**deal_model.model_dump()))
            return deals
        except Exception as e:
            print(f"Error fetching deals: {e}")
            return []


@strawberry.type
class Mutation:
    @strawberry.mutation
    async def add_deal(
        self,
        info: Info[GraphQLContext, None],
        amount: float,
        borrower: str,
        interest_rate: float,
        term_months: int
    ) -> Deal:
        """Add a new deal to the pipeline."""
        context = info.context
        try:
            now = datetime.utcnow().isoformat() + "Z"
            deal_data = {
                "amount": amount,
                "borrower": borrower,
                "status": "pending",
                "interest_rate": interest_rate,
                "term_months": term_months,
                "created_at": now,
                "updated_at": now
            }
            
            mongodb_client = context["mongodb"]
            redis_client = context["redis"]

            deal_id = await mongodb_client.insert_one("deals", deal_data)
            deal_data["_id"] = deal_id
            
            # Publish ADD event to Redis stream
            await redis_client.publish("deals:stream", {
                "event_type": "ADD",
                "deal": json.dumps(deal_data)
            })
            
            # Validate and convert to GraphQL type
            deal_model = DealModel.model_validate(
                {
                    "id": deal_id,
                    "amount": amount,
                    "borrower": borrower,
                    "status": "pending",
                    "interest_rate": interest_rate,
                    "term_months": term_months,
                    "created_at": now,
                    "updated_at": now,
                }
            )
            return Deal(**deal_model.model_dump())
        except Exception as e:
            print(f"Error adding deal: {e}")
            raise Exception(f"Failed to add deal: {str(e)}")
    
    @strawberry.mutation
    async def delete_deal(self, info: Info[GraphQLContext, None], id: str) -> bool:
        """Delete a deal by ID."""
        context = info.context
        try:
            mongodb_client = context["mongodb"]
            redis_client = context["redis"]

            # Get deal before deleting for event
            deal_data = await mongodb_client.find_by_id("deals", id)
            
            deleted = await mongodb_client.delete_by_id("deals", id)
            
            if deleted and deal_data:
                # Publish DELETE event to Redis stream
                await redis_client.publish("deals:stream", {
                    "event_type": "DELETE",
                    "deal": json.dumps(deal_data)
                })
            
            return deleted
        except Exception as e:
            print(f"Error deleting deal: {e}")
            return False


@strawberry.type
class Subscription:
    @strawberry.subscription
    async def deal_updates(
        self,
        info: Info[GraphQLContext, None],
        from_id: Optional[str] = None,
    ) -> AsyncGenerator[DealEvent, None]:
        """
        Subscribe to deal updates (add/update/delete) from Redis stream.

        Args:
            info: GraphQL execution info providing the context.
            from_id: Optional Redis Stream ID to start after (exclusive replay).
        """
        context = info.context
        redis_client = context["redis"]
        stream_name = "deals:stream"

        start_id = from_id or "$"

        async for _message_id, message_data in redis_client.subscribe_stream(
            stream_name=stream_name,
            start_id=start_id,
            block_ms=1000,
            count=10,
        ):
            event_type = message_data.get("event_type", "")
            deal_json = message_data.get("deal", "{}")

            try:
                deal_data = json.loads(deal_json)
                deal_dict = {
                    "id": deal_data.get("_id", ""),
                    "amount": deal_data.get("amount", 0.0),
                    "borrower": deal_data.get("borrower", ""),
                    "status": deal_data.get("status", "pending"),
                    "interest_rate": deal_data.get("interest_rate", 0.0),
                    "term_months": deal_data.get("term_months", 0),
                    "created_at": deal_data.get("created_at", ""),
                    "updated_at": deal_data.get("updated_at", ""),
                }
                deal_model = DealModel.model_validate(deal_dict)
                deal = Deal(**deal_model.model_dump())

                yield DealEvent(
                    event_type=event_type,
                    deal=deal,
                )
            except json.JSONDecodeError as exc:
                print(f"Error parsing deal JSON: {exc}")
                continue

