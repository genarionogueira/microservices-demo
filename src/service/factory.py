"""Factory function for creating microservices with the service framework."""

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

# Load environment variables
load_dotenv()


# Registry for converted Strawberry types per service
_TYPE_REGISTRY: Dict[str, Dict[str, Type]] = {}


def register_strawberry_types(service_name: str, types_map: Dict[str, Type]) -> None:
    """Register converted Strawberry types for a service."""
    _TYPE_REGISTRY[service_name] = types_map


def get_strawberry_types(service_name: str) -> Dict[str, Type]:
    """Get all converted Strawberry types for a service."""
    return _TYPE_REGISTRY.get(service_name, {})


def get_strawberry_type(service_name: str, type_name: str) -> Optional[Type]:
    """Get a specific converted Strawberry type for a service."""
    return get_strawberry_types(service_name).get(type_name)


def get_context() -> GraphQLContext:
    """Get GraphQL context for each request."""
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
    """
    Create a FastAPI service with GraphQL, datasources, and common infrastructure.
    
    Args:
        service_name: Name of the service (used for heartbeat)
        pydantic_models: Dictionary mapping model names to Pydantic model classes
        query_resolver: Optional Query resolver class
        mutation_resolver: Optional Mutation resolver class
        subscription_resolver: Optional Subscription resolver class
        background_services: Optional list of background service classes
        title: Optional service title (defaults to service_name)
        version: Service version
        health_check_callback: Optional callback for custom health check data
        enable_federation: Enable Apollo Federation support
        additional_types: Additional Strawberry types to include in schema (e.g., federation extensions)
    
    Returns:
        Configured FastAPI application
    """
    
    # Convert Pydantic models to Strawberry types and register them
    strawberry_types = convert_models(pydantic_models)
    register_strawberry_types(service_name, strawberry_types)
    
    # Create GraphQL schema (federation or standard)
    if enable_federation:
        # For federation, we need to collect all strawberry types to register them
        # This includes any federation types defined in the resolvers module
        schema = FederationSchema(
            query=query_resolver,
            mutation=mutation_resolver,
            subscription=subscription_resolver,
            types=additional_types or [],
            enable_federation_2=True
        )
    else:
        schema = Schema(
            query=query_resolver,
            mutation=mutation_resolver,
            subscription=subscription_resolver
        )
    
    # Create lifespan manager
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        """Manage application lifespan: startup and shutdown."""
        # Startup
        print("Initializing Redis connection...")
        RedisClient.initialize()
        await RedisClient.test_connection()
        
        print("Initializing MongoDB connection...")
        MongoDBClient.initialize()
        await MongoDBClient.test_connection()
        
        print("Starting heartbeat service...")
        await HeartbeatService.start(service_name=service_name)
        
        # Start background services
        if background_services:
            for bg_service in background_services:
                print(f"Starting {bg_service.__name__}...")
                await bg_service.start()
        
        yield
        
        # Shutdown
        if background_services:
            for bg_service in reversed(background_services):
                print(f"Stopping {bg_service.__name__}...")
                await bg_service.stop()
        
        print("Stopping heartbeat service...")
        await HeartbeatService.stop()
        
        print("Closing Redis connection...")
        await RedisClient.close()
        
        print("Closing MongoDB connection...")
        await MongoDBClient.close()
    
    # Create FastAPI app
    app = FastAPI(
        title=title or service_name,
        version=version,
        lifespan=lifespan
    )
    
    # Create GraphQL router with context
    graphql_app = GraphQLRouter(schema, context_getter=get_context)
    app.include_router(graphql_app, prefix="/graphql")
    
    # Health check endpoint
    @app.get("/health")
    async def health_check():
        """Health check endpoint."""
        redis_healthy = await RedisClient.test_connection()
        mongo_healthy = await MongoDBClient.test_connection()
        heartbeat_running = HeartbeatService.is_running()
        
        health_data = {
            "status": "healthy" if (redis_healthy and mongo_healthy and heartbeat_running) else "degraded",
            "redis": "connected" if redis_healthy else "disconnected",
            "mongodb": "connected" if mongo_healthy else "disconnected",
            "heartbeat": "running" if heartbeat_running else "stopped"
        }
        
        # Add background service statuses
        if background_services:
            for bg_service in background_services:
                service_name_key = bg_service.__name__.lower().replace("service", "")
                if hasattr(bg_service, "is_running"):
                    health_data[service_name_key] = "running" if bg_service.is_running() else "stopped"
                else:
                    health_data[service_name_key] = "unknown"
        
        # Add custom health check data if provided
        if health_check_callback:
            custom_data = health_check_callback()
            health_data.update(custom_data)
        
        return health_data
    
    return app

