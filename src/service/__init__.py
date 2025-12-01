"""Service framework for creating microservices with GraphQL, FastAPI, and datasources."""

from .factory import (
    create_service,
    get_strawberry_type,
    get_strawberry_types,
    register_strawberry_types,
)
from .context import GraphQLContext
from .event_consumer import EventConsumer

__all__ = [
    "create_service",
    "GraphQLContext",
    "get_strawberry_type",
    "get_strawberry_types",
    "register_strawberry_types",
    "EventConsumer",
]


