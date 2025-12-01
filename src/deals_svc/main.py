"""Main entry point for the deals microservice.

This module bootstraps the deals service by assembling all its components:
    - Domain models (Deal, DealEvent)
    - GraphQL resolvers (queries, mutations, subscriptions)
    - Background services (origination)
    - Federation support (can be composed into supergraph)

Service Responsibilities:
    - Manage deal lifecycle (create, read, update, delete)
    - Automatically originate new deals every few seconds (can be disabled)
    - Publish deal events to Redis stream for other services
    - Provide GraphQL API for deal operations
    - Support federation (trading service extends Deal with trades field)

Architecture:
    This service follows a simple CQRS-like pattern:
        - Commands: Mutations modify deal state, publish events
        - Queries: Resolve current deal state from MongoDB
        - Events: Published to Redis Streams for cross-service communication
        - Subscriptions: Real-time notifications to GraphQL clients

Environment Variables:
    ORIGINATION_ENABLED: Set to "false" to disable auto-generation (default: "true")

Running the Service:
    uvicorn src.deals_svc.main:app --host 0.0.0.0 --port 8000

Docker Compose:
    Service runs as "deals-svc" container, configured in docker-compose.yml
"""

import os

try:
    # Local development import path (when src is on PYTHONPATH)
    from service import create_service
except ImportError:  # pragma: no cover - runtime fallback for Docker
    # Docker/runtime environment import path
    from src.service import create_service

from .models import Deal, DealEvent
from .resolvers import Query, Mutation, Subscription
from .origination import OriginationService

# Check if auto-origination should be enabled
ORIGINATION_ENABLED = os.getenv("ORIGINATION_ENABLED", "true").lower() == "true"

# Conditionally include OriginationService
background_services = [OriginationService] if ORIGINATION_ENABLED else []

# Create the FastAPI application using the service factory
app = create_service(
    # Service identifier (appears in logs, heartbeats, health checks)
    service_name="deals-svc",
    
    # Domain models to auto-convert to GraphQL types
    pydantic_models={"Deal": Deal, "DealEvent": DealEvent},
    
    # GraphQL operation resolvers
    query_resolver=Query,           # queries { deals { ... } }
    mutation_resolver=Mutation,     # mutation { addDeal(...) { ... } }
    subscription_resolver=Subscription,  # subscription { dealUpdates { ... } }
    
    # Background services (started during app lifespan)
    background_services=background_services,  # Conditionally includes OriginationService
    
    # Service metadata
    title="Deals Origination Service",
    
    # Federation: Enable this service to participate in a supergraph
    # Trading service will extend Deal type with trades field
    enable_federation=True,
)
