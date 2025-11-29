"""Service factory for creating FastAPI microservices with GraphQL and federation.

This module provides the create_service() factory function, which is the heart of
the microservices framework. It assembles all the components needed for a complete
microservice:
    - FastAPI application
    - GraphQL endpoint (with Apollo Federation support)
    - Database clients (MongoDB, Redis)
    - Background services (heartbeat, custom services)
    - Health check endpoint
    - Lifespan management (startup/shutdown)

Architecture - Service Factory Pattern:
    Instead of manually configuring each service with boilerplate code, the factory
    provides a declarative API where you specify what you want and it wires
    everything together correctly.

Typical Service Structure (created by factory):
    FastAPI App
    ├── /graphql → Strawberry GraphQL endpoint
    ├── /health → Health check endpoint
    └── Lifespan Manager
        ├── Startup: Initialize DB clients, start background services
        └── Shutdown: Stop background services, close connections

Federation Support:
    The factory can create either standalone GraphQL services or Apollo Federation
    subgraphs that compose into a unified supergraph. Federation enables:
        - One service to extend types from another
        - Gateway to compose multiple subgraphs into single API
        - Independent deployment of services

Example Usage:
    from service import create_service
    from .models import Deal
    from .resolvers import Query, Mutation
    
    app = create_service(
        service_name="deals-svc",
        pydantic_models={"Deal": Deal},
        query_resolver=Query,
        mutation_resolver=Mutation,
        enable_federation=True
    )
"""

from contextlib import asynccontextmanager
from typing import Any, Callable, Dict, List, Optional, Type

from fastapi import FastAPI
from pydantic import BaseModel
from strawberry import Schema
from strawberry.federation import Schema as FederationSchema
from strawberry.fastapi import GraphQLRouter
from dotenv import load_dotenv

from .datasources import MongoDBClient, RedisClient
from .heartbeat import HeartbeatService
from .context import GraphQLContext
from .schema_converter import convert_models
from .types import BackgroundService

# Load environment variables from .env file (if present)
load_dotenv()


# Global registry for converted Strawberry types
# Maps service_name → {type_name → StrawberryType}
# This allows services to look up auto-generated types if needed
_TYPE_REGISTRY: Dict[str, Dict[str, Type]] = {}


def register_strawberry_types(service_name: str, types_map: Dict[str, Type]) -> None:
    """Register auto-converted Strawberry types for a service.
    
    Stores the Pydantic→Strawberry converted types in a global registry for
    potential lookup by other parts of the service.
    
    Args:
        service_name: Name of the service (e.g., "deals-svc")
        types_map: Dictionary mapping type names to Strawberry type classes
    
    Note:
        Called internally by create_service(). Rarely needed in application code.
    """
    _TYPE_REGISTRY[service_name] = types_map


def get_strawberry_types(service_name: str) -> Dict[str, Type]:
    """Get all converted Strawberry types for a service.
    
    Args:
        service_name: Name of the service
    
    Returns:
        Dictionary of type_name → StrawberryType, or empty dict if not found
    
    Example:
        types = get_strawberry_types("deals-svc")
        DealType = types.get("Deal")
    """
    return _TYPE_REGISTRY.get(service_name, {})


def get_strawberry_type(service_name: str, type_name: str) -> Optional[Type]:
    """Get a specific converted Strawberry type for a service.
    
    Args:
        service_name: Name of the service
        type_name: Name of the type (e.g., "Deal")
    
    Returns:
        The Strawberry type class, or None if not found
    
    Example:
        DealType = get_strawberry_type("deals-svc", "Deal")
        if DealType:
            deal = DealType(id="123", amount=50000, borrower="Acme")
    """
    return get_strawberry_types(service_name).get(type_name)


def get_context() -> GraphQLContext:
    """Create a GraphQL context for each request.
    
    This function is called by Strawberry's GraphQL router for every GraphQL
    request to create the context object that will be passed to resolvers.
    
    Returns:
        GraphQLContext: Fresh context with datasource references
    
    Note:
        The context is request-scoped (created per request) but the datasources
        it references are singletons (shared across requests).
    
    Example:
        # Configured in GraphQLRouter:
        graphql_app = GraphQLRouter(schema, context_getter=get_context)
        
        # Then in resolvers:
        @strawberry.field
        async def deals(self, info: Info[GraphQLContext, None]):
            context = info.context
            return await context["mongodb"].find("deals")
    """
    return GraphQLContext()


def create_service(
    service_name: str,
    pydantic_models: Dict[str, Type[BaseModel]],
    query_resolver: Optional[Type] = None,
    mutation_resolver: Optional[Type] = None,
    subscription_resolver: Optional[Type] = None,
    background_services: Optional[List[Type[BackgroundService]]] = None,
    title: Optional[str] = None,
    version: str = "0.1.0",
    health_check_callback: Optional[Callable[[], Dict[str, Any]]] = None,
    enable_federation: bool = False,
    additional_types: Optional[List[Type]] = None
) -> FastAPI:
    """Create a fully-configured FastAPI microservice with GraphQL.
    
    This is the main factory function that assembles all components of a microservice.
    It handles the complex wiring of:
        - FastAPI application creation
        - GraphQL schema generation (with optional Federation)
        - Database client initialization
        - Background service lifecycle management
        - Health check endpoint
        - Environment configuration
    
    The factory follows the "convention over configuration" principle - sensible
    defaults are provided but everything can be customized.
    
    Args:
        service_name: Identifier for this service (e.g., "deals-svc", "trading-svc")
                     Used in heartbeats and logging. Should be unique per service.
        
        pydantic_models: Domain models for auto-conversion to GraphQL types
                        Format: {"TypeName": PydanticModelClass}
                        Example: {"Deal": DealModel, "Trade": TradeModel}
        
        query_resolver: Strawberry Query class with @strawberry.type decorator
                       Contains @strawberry.field methods for GraphQL queries
                       Example: class Query with async def deals(self) -> List[Deal]
        
        mutation_resolver: Strawberry Mutation class for GraphQL mutations
                          Contains @strawberry.mutation methods
                          Example: class Mutation with async def add_deal(...) -> Deal
        
        subscription_resolver: Strawberry Subscription class for GraphQL subscriptions
                              Contains @strawberry.subscription async generators
                              Example: class Subscription with async def deal_updates(...)
        
        background_services: List of service classes conforming to BackgroundService protocol
                            Started during application startup, stopped during shutdown
                            Example: [OriginationService, TradingService]
        
        title: Human-readable service title (defaults to service_name if not provided)
              Shows in FastAPI docs and OpenAPI schema
        
        version: Service version string (defaults to "0.1.0")
                Used in OpenAPI schema and health checks
        
        health_check_callback: Optional function returning custom health check data
                              Signature: () -> Dict[str, Any]
                              Data merged into /health endpoint response
        
        enable_federation: Enable Apollo Federation for this service (default: False)
                          True = Create a federation subgraph (can extend other types)
                          False = Create standalone GraphQL service
        
        additional_types: Extra Strawberry types to include in schema
                         Mainly used for federation type extensions
                         Example: [Deal, Trade] where Deal extends a type from another service
    
    Returns:
        Configured FastAPI application ready to run with uvicorn
    
    Example - Basic Service:
        from service import create_service
        from .models import Deal
        from .resolvers import Query, Mutation
        
        app = create_service(
            service_name="deals-svc",
            pydantic_models={"Deal": Deal},
            query_resolver=Query,
            mutation_resolver=Mutation,
            title="Deals Service"
        )
        
        # Run with: uvicorn main:app --host 0.0.0.0 --port 8000
    
    Example - Federation Service with Background Tasks:
        app = create_service(
            service_name="trading-svc",
            pydantic_models={"Trade": Trade},
            query_resolver=Query,
            background_services=[TradingEngine],
            enable_federation=True,
            additional_types=[Deal, Trade]  # Deal is extended from deals-svc
        )
    
    Lifecycle:
        1. Function call creates and configures FastAPI app
        2. Uvicorn starts the app
        3. Lifespan startup:
           - Initialize Redis client
           - Initialize MongoDB client
           - Start HeartbeatService
           - Start background services
        4. App handles requests
        5. Lifespan shutdown (on SIGTERM/SIGINT):
           - Stop background services (reverse order)
           - Stop HeartbeatService
           - Close Redis connection
           - Close MongoDB connection
    
    Design Patterns:
        - Factory Pattern: Encapsulates complex object creation
        - Dependency Injection: Services receive dependencies via context
        - Lifespan Management: Async context manager for startup/shutdown
        - Registry Pattern: Stores converted types for lookup
    
    Note:
        This function is synchronous (returns FastAPI app) but the app itself
        is async. The actual async initialization happens during lifespan startup.
    """
    
    # Step 1: Convert Pydantic models to Strawberry types
    # This enables using the same models for business logic and GraphQL schema
    strawberry_types = convert_models(pydantic_models)
    
    # Register converted types in global registry for potential lookup
    register_strawberry_types(service_name, strawberry_types)
    
    # Step 2: Create GraphQL schema (federation or standard)
    if enable_federation:
        # Federation mode: Create a subgraph that can participate in a supergraph
        # Key features:
        #   - Can define @key directives for entity resolution
        #   - Can extend types from other subgraphs
        #   - Gateway composes multiple subgraphs into unified schema
        schema = FederationSchema(
            query=query_resolver,
            mutation=mutation_resolver,
            subscription=subscription_resolver,
            types=additional_types or [],  # Include federation extensions
            enable_federation_2=True  # Use Apollo Federation v2 spec
        )
    else:
        # Standalone mode: Create a regular GraphQL schema
        schema = Schema(
            query=query_resolver,
            mutation=mutation_resolver,
            subscription=subscription_resolver
        )
    
    # Step 3: Create lifespan manager for startup/shutdown
    # This async context manager handles initialization and cleanup
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        """Manage application lifespan: startup and shutdown.
        
        This context manager is called by FastAPI when the application starts
        and stops. It ensures proper initialization order and graceful cleanup.
        
        Startup Order (matters for dependencies):
            1. Redis (used by heartbeat and background services)
            2. MongoDB (used by resolvers and background services)
            3. HeartbeatService (publishes to Redis)
            4. Background services (may use Redis and MongoDB)
        
        Shutdown Order (reverse of startup):
            1. Background services (stop consuming events)
            2. HeartbeatService (stop publishing)
            3. Redis connection (close pool)
            4. MongoDB connection (close pool)
        """
        # ===== STARTUP =====
        
        # Initialize Redis client (connection happens lazily on first use)
        print("Initializing Redis connection...")
        RedisClient.initialize()
        await RedisClient.test_connection()
        
        # Initialize MongoDB client (connection happens lazily on first use)
        print("Initializing MongoDB connection...")
        MongoDBClient.initialize()
        await MongoDBClient.test_connection()
        
        # Start heartbeat service (publishes every 1 second to Redis)
        print("Starting heartbeat service...")
        await HeartbeatService.start(service_name=service_name)
        
        # Start any custom background services (origination, trading, etc.)
        if background_services:
            for bg_service in background_services:
                print(f"Starting {bg_service.__name__}...")
                await bg_service.start()
        
        # ===== APPLICATION RUNS (yield control to FastAPI) =====
        yield
        
        # ===== SHUTDOWN (triggered by SIGTERM or SIGINT) =====
        
        # Stop background services first (in reverse order for symmetry)
        if background_services:
            for bg_service in reversed(background_services):
                print(f"Stopping {bg_service.__name__}...")
                await bg_service.stop()
        
        # Stop heartbeat service
        print("Stopping heartbeat service...")
        await HeartbeatService.stop()
        
        # Close database connections (connection pools)
        print("Closing Redis connection...")
        await RedisClient.close()
        
        print("Closing MongoDB connection...")
        await MongoDBClient.close()
    
    # Step 4: Create FastAPI application
    app = FastAPI(
        title=title or service_name,  # Use title if provided, else service_name
        version=version,
        lifespan=lifespan  # Attach our lifespan manager
    )
    
    # Step 5: Create and mount GraphQL endpoint
    # Strawberry's GraphQLRouter handles GraphQL requests and subscriptions
    graphql_app = GraphQLRouter(
        schema,
        context_getter=get_context  # Called once per GraphQL request
    )
    app.include_router(graphql_app, prefix="/graphql")
    
    # Step 6: Create health check endpoint
    # This endpoint reports the status of all service components
    @app.get("/health")
    async def health_check():
        """Health check endpoint returning service component statuses.
        
        Returns JSON with:
            - status: "healthy" (all components ok) or "degraded" (some issues)
            - redis: Connection status ("connected" or "disconnected")
            - mongodb: Connection status ("connected" or "disconnected")
            - heartbeat: Service status ("running" or "stopped")
            - [background services]: Status of each background service
            - [custom data]: Any data from health_check_callback
        
        Used by:
            - Load balancers for health checks
            - Monitoring systems (Prometheus, Datadog, etc.)
            - Administrators for debugging
            - API Gateway to determine subgraph availability
        
        Example Response:
            {
                "status": "healthy",
                "redis": "connected",
                "mongodb": "connected",
                "heartbeat": "running",
                "origination": "running"
            }
        """
        # Test database connections
        redis_healthy = await RedisClient.test_connection()
        mongo_healthy = await MongoDBClient.test_connection()
        heartbeat_running = HeartbeatService.is_running()
        
        # Overall status: healthy only if all core components are working
        health_data = {
            "status": "healthy" if (redis_healthy and mongo_healthy and heartbeat_running) else "degraded",
            "redis": "connected" if redis_healthy else "disconnected",
            "mongodb": "connected" if mongo_healthy else "disconnected",
            "heartbeat": "running" if heartbeat_running else "stopped"
        }
        
        # Add background service statuses
        if background_services:
            for bg_service in background_services:
                # Derive a short name for the health check field
                # e.g., "OriginationService" -> "origination"
                service_name_key = bg_service.__name__.lower().replace("service", "")
                
                # Check if service has is_running() method (should, per protocol)
                if hasattr(bg_service, "is_running"):
                    health_data[service_name_key] = "running" if bg_service.is_running() else "stopped"
                else:
                    health_data[service_name_key] = "unknown"
        
        # Merge custom health check data if callback provided
        if health_check_callback:
            custom_data = health_check_callback()
            health_data.update(custom_data)
        
        return health_data
    
    # Step 7: Return the configured FastAPI application
    # The app is ready to run with: uvicorn module:app --host 0.0.0.0 --port 8000
    return app

