"""GraphQL context class for the service framework."""

from typing import Any, Type, TypeVar

from pydantic import BaseModel

from .datasources import MongoDBClient, RedisClient


TModel = TypeVar("TModel", bound=BaseModel)


class GraphQLContext(dict):
    """
    GraphQL context that provides access to datasources and helpers.

    Strawberry's FastAPI integration expects the custom context to be either
    a dict or a class inheriting from its internal BaseContext type. To keep
    compatibility across Strawberry versions (and avoid importing BaseContext),
    we subclass dict and also expose attributes for convenience.
    """

    def __init__(self) -> None:
        super().__init__()
        # Datasource access (class-based, async methods on the classes)
        self["mongodb"] = MongoDBClient
        self["redis"] = RedisClient

    # Allow attribute-style access (context.mongodb / context.redis)
    def __getattr__(self, name: str) -> Any:  # pragma: no cover - simple delegation
        try:
            return self[name]
        except KeyError as exc:  # pragma: no cover - error path
            raise AttributeError(name) from exc

    def dict_to_pydantic(self, data: dict, model: Type[TModel]) -> TModel:
        """Parse and validate a dict into a Pydantic model."""
        return model.model_validate(data)

    def pydantic_to_strawberry(self, model: BaseModel, strawberry_type: Type[Any]) -> Any:
        """Convert a Pydantic model instance to a Strawberry type instance."""
        return strawberry_type(**model.model_dump())

