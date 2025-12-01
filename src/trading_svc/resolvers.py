"""GraphQL resolvers for the trading service.

This module implements the GraphQL API for the trading service, with a focus on
Apollo Federation patterns. It demonstrates:
    - Query resolvers for trades
    - Federation type extension (extending Deal from deals-svc)
    - Cross-service data composition
    - Subscriptions for real-time trade updates

GraphQL API:
    Provides queries for:
        - trades: Get all trades, optionally filtered by deal_id
        - Deal.trades: Get trades for a specific deal (federation extension)
    
    Provides subscriptions for:
        - trade_updates: Real-time notifications of trade events

Federation Pattern - Type Extension:
    This service extends the Deal type from deals-svc by adding a trades field.
    The extended type allows unified queries across services:
        
        query {
            deals {  # From deals-svc
                id
                amount
                borrower
                trades {  # From trading-svc (this extension)
                    amount
                    price
                    side
                }
            }
        }
    
    How It Works:
        1. Client queries gateway for deals with trades
        2. Gateway queries deals-svc for deals
        3. Gateway identifies Deal entities that need trades
        4. Gateway queries trading-svc Deal.trades resolver for each deal
        5. Gateway merges results and returns to client
    
    This pattern enables:
        - Service independence (each owns its data)
        - Rich data composition (unified API)
        - Separate deployment (services evolve independently)

Design Philosophy:
    The trading service doesn't know about the deals service directly. It only
    knows about the deal_id foreign key. The gateway handles the relationship,
    composing data from both services into a unified graph.
"""

import json
from typing import AsyncGenerator, List, Optional

import strawberry
from strawberry.types import Info

try:
    # Local development import path
    from service.context import GraphQLContext
except ImportError:  # pragma: no cover - runtime fallback for Docker
    # Docker/runtime environment import path
    from src.service.context import GraphQLContext

# Import Pydantic model for validation
from .models import Trade as TradeModel


@strawberry.type
class Trade:
    """Trade type representing a fill against a deal."""

    id: str
    deal_id: str
    amount: float
    price: float
    side: str
    status: str
    created_at: str
    updated_at: str
    # Progress tracking (optional - only present in subscription events)
    amount_traded_so_far: Optional[float] = None
    total_deal_amount: Optional[float] = None
    trade_index: Optional[int] = None
    total_trades_count: Optional[int] = None


@strawberry.federation.type(keys=["id"], extend=True)
class Deal:
    """Extended Deal type with trades from trading service."""

    id: str = strawberry.federation.field(external=True)

    @strawberry.field
    async def trades(
        self,
        info: Info[GraphQLContext, None],
        status: Optional[str] = None,
    ) -> Optional[List[Trade]]:
        """Get all trades for this deal, optionally filtered by status."""
        try:
            context = info.context
            mongodb_client = context.get("mongodb")
            
            if not mongodb_client:
                print(f"Warning: mongodb client not available in context for Deal.trades resolver")
                return []

            # Build filter: always filter by deal_id, optionally by status
            filter_dict = {"deal_id": self.id}
            if status is not None:
                filter_dict["status"] = status

            trades_data = await mongodb_client.find("trades", filter_dict=filter_dict)

            results: List[Trade] = []
            for trade_data in trades_data:
                try:
                    trade_dict = {
                        "id": trade_data.get("_id", ""),
                        "deal_id": trade_data.get("deal_id", ""),
                        "amount": trade_data.get("amount", 0.0),
                        "price": trade_data.get("price", 0.0),
                        "side": trade_data.get("side", ""),
                        "status": trade_data.get("status", ""),
                        "created_at": trade_data.get("created_at", ""),
                        "updated_at": trade_data.get("updated_at", ""),
                        # Progress fields (not in DB, only in events)
                        "amount_traded_so_far": trade_data.get("amount_traded_so_far"),
                        "total_deal_amount": trade_data.get("total_deal_amount"),
                        "trade_index": trade_data.get("trade_index"),
                        "total_trades_count": trade_data.get("total_trades_count"),
                    }
                    trade_model = TradeModel.model_validate(trade_dict)
                    results.append(Trade(**trade_model.model_dump()))
                except Exception as e:
                    print(f"Warning: Failed to parse trade data: {e}")
                    continue

            return results
        except Exception as e:
            print(f"Error in Deal.trades resolver: {e}")
            import traceback
            traceback.print_exc()
            # Return empty list instead of None to prevent null errors
            return []


@strawberry.type
class TradeEvent:
    """GraphQL type for trade events in subscriptions.
    
    Represents a single event in the trade lifecycle, used by the trade_updates
    subscription to notify clients of changes.
    
    Fields:
        event_type: Type of change ("ADD", "UPDATE", "DELETE")
        trade: The trade that changed (complete Trade object)
    """
    event_type: str
    trade: Trade


@strawberry.type
class Query:
    @strawberry.field
    async def trades(
        self,
        info: Info[GraphQLContext, None],
        deal_id: Optional[str] = None,
    ) -> List[Trade]:
        """Query trades, optionally filtered by deal_id."""
        context = info.context
        mongodb_client = context["mongodb"]

        filter_dict = {"deal_id": deal_id} if deal_id is not None else None
        trades_data = await mongodb_client.find("trades", filter_dict=filter_dict)

        results: List[Trade] = []
        for trade_data in trades_data:
            trade_dict = {
                "id": trade_data.get("_id", ""),
                "deal_id": trade_data.get("deal_id", ""),
                "amount": trade_data.get("amount", 0.0),
                "price": trade_data.get("price", 0.0),
                "side": trade_data.get("side", ""),
                "status": trade_data.get("status", ""),
                "created_at": trade_data.get("created_at", ""),
                "updated_at": trade_data.get("updated_at", ""),
                # Progress fields (not in DB, only in events)
                "amount_traded_so_far": trade_data.get("amount_traded_so_far"),
                "total_deal_amount": trade_data.get("total_deal_amount"),
                "trade_index": trade_data.get("trade_index"),
                "total_trades_count": trade_data.get("total_trades_count"),
            }
            trade_model = TradeModel.model_validate(trade_dict)
            results.append(Trade(**trade_model.model_dump()))

        return results


@strawberry.type
class Subscription:
    """GraphQL Subscription root type for trading service.
    
    Subscriptions enable real-time updates to clients over WebSocket connections.
    Clients can subscribe to trade events and receive updates as they happen.
    """
    
    @strawberry.subscription
    async def trade_updates(
        self,
        info: Info[GraphQLContext, None],
        from_id: Optional[str] = None,
    ) -> AsyncGenerator[TradeEvent, None]:
        """Subscribe to real-time trade lifecycle events.
        
        This subscription streams trade changes (add/update/delete) to clients in
        real-time. Events come from the "trades:stream" Redis Stream, which is
        populated by the trading engine.
        
        Replay Capability:
            The from_id parameter enables event replay. Clients can:
                - Start with "$" to receive only new events (default)
                - Start with "0" to replay entire history
                - Start with a specific ID to resume from that point
            
            This is useful for:
                - Recovering from disconnections (resume where you left off)
                - Catching up on missed events
                - Debugging (replay historical events)
        
        Args:
            info: GraphQL execution info providing context
            from_id: Redis Stream ID to start after (optional)
                    - None or "$": Only new events (default)
                    - "0": Replay all events from beginning
                    - "1234567890-0": Start after this specific message
        
        Yields:
            TradeEvent objects with event_type and trade data
        
        Example Subscription:
            subscription {
                tradeUpdates {
                    eventType
                    trade {
                        id
                        dealId
                        amount
                        price
                        side
                        status
                    }
                }
            }
        
        Example with Replay:
            subscription {
                tradeUpdates(fromId: "0") {  # Replay all events
                    eventType
                    trade { id dealId }
                }
            }
        """
        context = info.context
        redis_client = context["redis"]
        stream_name = "trades:stream"

        # Determine starting point in the stream
        # "$" means "only new messages from now on"
        start_id = from_id or "$"

        # Subscribe to Redis Stream as an async generator
        # This yields (message_id, message_data) tuples as events arrive
        async for _message_id, message_data in redis_client.subscribe_stream(
            stream_name=stream_name,
            start_id=start_id,
            block_ms=1000,  # Block up to 1 second waiting for new messages
            count=10,  # Read up to 10 messages per batch
        ):
            # Extract event type and trade data from Redis message
            event_type = message_data.get("event_type", "")
            trade_json = message_data.get("trade", "{}")

            try:
                # Parse JSON-encoded trade data
                trade_data = json.loads(trade_json)
                
                # Map to Pydantic model structure
                trade_dict = {
                    "id": trade_data.get("_id", ""),
                    "deal_id": trade_data.get("deal_id", ""),
                    "amount": trade_data.get("amount", 0.0),
                    "price": trade_data.get("price", 0.0),
                    "side": trade_data.get("side", ""),
                    "status": trade_data.get("status", ""),
                    "created_at": trade_data.get("created_at", ""),
                    "updated_at": trade_data.get("updated_at", ""),
                    # Progress fields (injected by engine when publishing events)
                    "amount_traded_so_far": trade_data.get("amount_traded_so_far"),
                    "total_deal_amount": trade_data.get("total_deal_amount"),
                    "trade_index": trade_data.get("trade_index"),
                    "total_trades_count": trade_data.get("total_trades_count"),
                }
                
                # Validate with Pydantic
                trade_model = TradeModel.model_validate(trade_dict)
                
                # Convert to GraphQL type
                trade = Trade(**trade_model.model_dump())

                # Yield event to client (sent over WebSocket)
                yield TradeEvent(
                    event_type=event_type,
                    trade=trade,
                )
                
            except json.JSONDecodeError as exc:
                # Malformed event - log and skip (don't crash subscription)
                print(f"Error parsing trade JSON: {exc}")
                continue


