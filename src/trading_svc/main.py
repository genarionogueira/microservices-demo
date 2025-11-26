"""Main entry point for the trading service."""

try:
    # Local development, when src is on PYTHONPATH
    from service import create_service
except ImportError:  # pragma: no cover - runtime fallback for Docker
    # Docker/runtime environment, where we import via the src package
    from src.service import create_service

from .models import Trade as TradeModel
from .resolvers import Query, Deal, Trade
from .engine import TradingService


app = create_service(
    service_name="trading-svc",
    pydantic_models={"Trade": TradeModel},
    query_resolver=Query,
    mutation_resolver=None,
    subscription_resolver=None,
    background_services=[TradingService],
    title="Trading Service",
    enable_federation=True,
    additional_types=[Deal, Trade],
)


