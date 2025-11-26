"""Main entry point for the deals service."""

try:
    # Local development, when src is on PYTHONPATH
    from service import create_service
except ImportError:  # pragma: no cover - runtime fallback for Docker
    # Docker/runtime environment, where we import via the src package
    from src.service import create_service

from .models import Deal, DealEvent
from .resolvers import Query, Mutation, Subscription
from .origination import OriginationService

app = create_service(
    service_name="deals-svc",
    pydantic_models={"Deal": Deal, "DealEvent": DealEvent},
    query_resolver=Query,
    mutation_resolver=Mutation,
    subscription_resolver=Subscription,
    background_services=[OriginationService],
    title="Deals Origination Service",
    enable_federation=True,
)
