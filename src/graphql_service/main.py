from contextlib import asynccontextmanager
from fastapi import FastAPI
from strawberry.fastapi import GraphQLRouter
from dotenv import load_dotenv

from .schema import schema
from .redis_client import RedisClient
from .mongodb_client import MongoDBClient
from .heartbeat import HeartbeatService

# Load environment variables
load_dotenv()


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
    await HeartbeatService.start()
    
    yield
    
    # Shutdown
    print("Stopping heartbeat service...")
    await HeartbeatService.stop()
    
    print("Closing Redis connection...")
    await RedisClient.close()
    
    print("Closing MongoDB connection...")
    await MongoDBClient.close()


app = FastAPI(
    title="GraphQL Microservice with Redis & MongoDB",
    version="0.1.0",
    lifespan=lifespan
)

graphql_app = GraphQLRouter(schema)
app.include_router(graphql_app, prefix="/graphql")


@app.get("/health")
async def health_check():
    """Health check endpoint."""
    redis_healthy = await RedisClient.test_connection()
    mongo_healthy = await MongoDBClient.test_connection()
    
    return {
        "status": "healthy" if (redis_healthy and mongo_healthy) else "degraded",
        "redis": "connected" if redis_healthy else "disconnected",
        "mongodb": "connected" if mongo_healthy else "disconnected"
    }

