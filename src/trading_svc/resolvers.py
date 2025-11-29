"""GraphQL resolvers for the trading service.

This module implements the GraphQL API for the trading service, with a focus on
Apollo Federation patterns. It demonstrates:
    - Query resolvers for trades
    - Federation type extension (extending Deal from deals-svc)
    - Cross-service data composition

GraphQL API:
    Provides queries for:
        - trades: Get all trades, optionally filtered by deal_id
        - Deal.trades: Get trades for a specific deal (federation extension)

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

from typing import List, Optional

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
            }
            trade_model = TradeModel.model_validate(trade_dict)
            results.append(Trade(**trade_model.model_dump()))

        return results


