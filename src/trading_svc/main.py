"""Main entry point for the trading microservice.

This module bootstraps the trading service by assembling all its components:
    - Domain models (Trade)
    - GraphQL resolvers (queries, federation extensions)
    - Background services (trading engine)
    - Federation support (extends Deal type from deals service)

Service Responsibilities:
    - Listen for deal events on Redis Stream
    - Generate trades to fill deals
    - Provide GraphQL API for trade queries
    - Extend Deal type with trades field (Apollo Federation)
    - Store trades in MongoDB

Architecture - Event Consumer Pattern:
    This service is primarily event-driven. It doesn't create deals; it reacts
    to them:
        1. Deals service publishes deal ADD event
        2. Trading service consumes event
        3. Trading engine generates trades for the deal
        4. Trades are stored and queryable via GraphQL
    
    This pattern enables:
        - Loose coupling between services
        - Independent scaling (can run multiple trading service instances)
        - Resilience (deals service works even if trading service is down)

Federation - Extending Deal Type:
    The trading service extends the Deal type from deals-svc with a trades field.
    This allows unified queries across both services:
        
        query {
            deals {  # From deals-svc
                id
                amount
                borrower
                trades {  # From trading-svc (extension)
                    amount
                    price
                    side
                }
            }
        }
    
    The gateway composes these services into a single API, resolving:
        - deals from deals-svc
        - trades from trading-svc
        - merging the results transparently

Running the Service:
    uvicorn src.trading_svc.main:app --host 0.0.0.0 --port 8001

Docker Compose:
    Service runs as "trading-svc" container, configured in docker-compose.yml
"""

try:
    # Local development import path
    from service import create_service
except ImportError:  # pragma: no cover - runtime fallback for Docker
    # Docker/runtime environment import path
    from src.service import create_service

from .models import Trade as TradeModel
from .resolvers import Query, Subscription, Deal, Trade
from .engine import TradingService


# Create the FastAPI application using the service factory
app = create_service(
    # Service identifier
    service_name="trading-svc",
    
    # Domain models to auto-convert to GraphQL types
    pydantic_models={"Trade": TradeModel},
    
    # GraphQL operation resolvers
    query_resolver=Query,  # queries { trades { ... } }
    mutation_resolver=None,  # No mutations (trades are auto-generated)
    subscription_resolver=Subscription,  # subscriptions { tradeUpdates { ... } }
    
    # Background services
    background_services=[TradingService],  # Consumes deal events, generates trades
    
    # Service metadata
    title="Trading Service",
    
    # Federation: Enable this service to participate in supergraph
    enable_federation=True,
    
    # Additional types for federation schema
    # Deal: Extension of deals-svc Deal type (adds trades field)
    # Trade: Our core type (included in federation schema)
    additional_types=[Deal, Trade],
)


