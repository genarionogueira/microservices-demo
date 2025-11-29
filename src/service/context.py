"""GraphQL context for dependency injection in resolvers.

This module implements the GraphQL context pattern, providing resolvers with access
to shared resources like database clients and utility functions. The context is
created for each request and passed to all resolvers via Strawberry's Info parameter.

Architecture:
    - Context inherits from dict for Strawberry compatibility
    - Provides datasource clients as class references (stateless pattern)
    - Offers helper methods for common data transformations
    - Created once per request via the factory's get_context() function

Design Pattern: Dependency Injection
    Instead of resolvers importing and managing their own database connections,
    they receive a context object with everything they need. This enables:
        - Easier testing (mock the context)
        - Better resource management (connections shared across resolvers)
        - Flexibility (swap implementations without changing resolvers)
"""

from typing import Any, Type, TypeVar

from pydantic import BaseModel

from .datasources import MongoDBClient, RedisClient


# Type variable for generic Pydantic model operations
TModel = TypeVar("TModel", bound=BaseModel)


class GraphQLContext(dict):
    """GraphQL context providing datasources and utilities to resolvers.
    
    This context is created for each GraphQL request and passed to resolvers via
    the Strawberry Info parameter. Resolvers access datasources like:
        
        @strawberry.field
        async def my_field(self, info: Info[GraphQLContext, None]) -> MyType:
            context = info.context
            data = await context["mongodb"].find("collection_name")
            return process(data)
    
    Design Decision - Dict Subclass:
        Strawberry's FastAPI integration expects context to be a dict or inherit
        from BaseContext. We use dict for maximum compatibility and to avoid
        importing Strawberry internals that may change across versions.
    
    Design Decision - Class References vs Instances:
        We store MongoDBClient and RedisClient as class references (not instances)
        because they manage their own singleton connections. This pattern:
            - Avoids creating multiple connection pools
            - Makes testing easier (patch the class methods)
            - Follows the "skinny context" principle (context is just a router)
    
    Attributes:
        mongodb (MongoDBClient): Class reference for MongoDB operations
        redis (RedisClient): Class reference for Redis operations
    
    Example:
        # In a resolver:
        context = info.context
        
        # Dict-style access (explicit):
        deals = await context["mongodb"].find("deals")
        
        # Attribute-style access (convenience):
        deals = await context.mongodb.find("deals")
    """

    def __init__(self) -> None:
        """Initialize the context with datasource references.
        
        Sets up the context dictionary with references to datasource client classes.
        These classes provide async methods for database operations and manage their
        own connection pools internally.
        
        Note:
            This is called once per GraphQL request by the context_getter function
            configured in the GraphQL router.
        """
        super().__init__()
        # Store class references (not instances) for stateless datasource access
        self["mongodb"] = MongoDBClient
        self["redis"] = RedisClient

    def __getattr__(self, name: str) -> Any:  # pragma: no cover - simple delegation
        """Enable attribute-style access to context items.
        
        Allows using context.mongodb instead of context["mongodb"] for cleaner
        resolver code. This is syntactic sugar - both approaches are equivalent.
        
        Args:
            name: The attribute name to retrieve
        
        Returns:
            The value from the underlying dict
        
        Raises:
            AttributeError: If the attribute doesn't exist in the context dict
        
        Example:
            context.mongodb.find("deals")  # Same as context["mongodb"].find("deals")
        """
        try:
            return self[name]
        except KeyError as exc:  # pragma: no cover - error path
            raise AttributeError(name) from exc

    def dict_to_pydantic(self, data: dict, model: Type[TModel]) -> TModel:
        """Parse and validate a dictionary into a Pydantic model.
        
        This helper method centralizes the pattern of converting raw dictionaries
        (e.g., from MongoDB) into validated Pydantic models. It ensures data
        integrity and provides clear error messages when validation fails.
        
        Args:
            data: Dictionary containing the data to validate
            model: Pydantic model class to validate against
        
        Returns:
            Validated instance of the Pydantic model
        
        Raises:
            pydantic.ValidationError: If data doesn't match the model schema
        
        Example:
            deal_data = await context.mongodb.find_by_id("deals", deal_id)
            deal_model = context.dict_to_pydantic(deal_data, DealModel)
        """
        return model.model_validate(data)

    def pydantic_to_strawberry(self, model: BaseModel, strawberry_type: Type[Any]) -> Any:
        """Convert a Pydantic model instance to a Strawberry GraphQL type.
        
        GraphQL resolvers work with Strawberry types, but business logic often works
        with Pydantic models (for validation). This helper bridges the gap by
        extracting the validated data from a Pydantic model and instantiating the
        corresponding Strawberry type.
        
        Args:
            model: Pydantic model instance with validated data
            strawberry_type: Strawberry type class to instantiate
        
        Returns:
            Instance of the Strawberry type with data from the Pydantic model
        
        Example:
            deal_model = DealModel.model_validate(deal_data)  # Pydantic validation
            deal_gql = context.pydantic_to_strawberry(deal_model, Deal)  # GraphQL type
            return deal_gql
        """
        return strawberry_type(**model.model_dump())

