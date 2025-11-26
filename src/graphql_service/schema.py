import asyncio
from datetime import datetime
from typing import AsyncGenerator, List, Dict, Any, Optional
import strawberry
from strawberry.scalars import JSON
from .redis_client import RedisClient
from .mongodb_client import MongoDBClient


@strawberry.type
class Heartbeat:
    """Heartbeat message type."""
    id: str
    timestamp: str
    service_name: str


@strawberry.type
class TestData:
    """Test data type for MongoDB operations."""
    _id: str
    data: str


@strawberry.type
class Query:
    @strawberry.field
    def hello(self, name: str = "World") -> str:
        """A simple hello query that greets the user."""
        return f"Hello, {name}!"
    
    @strawberry.field
    async def test_redis_connection(self) -> bool:
        """Test Redis connectivity."""
        return await RedisClient.test_connection()
    
    @strawberry.field
    async def test_mongo_read(self, limit: int = 10) -> List[JSON]:
        """Read test data from MongoDB."""
        try:
            data = await MongoDBClient.find_test_data("test_data", {})
            return data[:limit]
        except Exception as e:
            return [{"error": str(e)}]


@strawberry.type
class Mutation:
    @strawberry.mutation
    async def test_mongo_write(self, data: str) -> str:
        """Write test data to MongoDB."""
        try:
            document = {
                "data": data,
                "created_at": datetime.utcnow().isoformat() + "Z"
            }
            inserted_id = await MongoDBClient.insert_test_data("test_data", document)
            return f"Inserted with ID: {inserted_id}"
        except Exception as e:
            return f"Error: {str(e)}"


@strawberry.type
class Subscription:
    @strawberry.subscription
    async def heartbeat(self) -> AsyncGenerator[Heartbeat, None]:
        """Subscribe to heartbeat messages from Redis stream."""
        # Start from latest messages for new subscriptions
        last_id = "$"
        stream_name = "heartbeat:stream"
        
        while True:
            try:
                messages = await RedisClient.read_stream(stream_name, last_id, count=1)
                
                if messages:
                    for stream, stream_messages in messages:
                        for message_id, message_data in stream_messages:
                            last_id = message_id
                            yield Heartbeat(
                                id=message_data.get("id", ""),
                                timestamp=message_data.get("timestamp", ""),
                                service_name=message_data.get("service_name", "")
                            )
                # If no messages, xread will return empty list after block timeout
                # The next iteration will continue waiting for new messages
            except Exception as e:
                # On error, wait before retrying
                print(f"Subscription error: {e}")
                await asyncio.sleep(1)


schema = strawberry.Schema(query=Query, mutation=Mutation, subscription=Subscription)

