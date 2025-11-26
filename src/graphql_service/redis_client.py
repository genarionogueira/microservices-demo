import os
from typing import Optional
import redis.asyncio as redis
from redis.asyncio import Redis


class RedisClient:
    """Async Redis client for stream operations."""
    
    _client: Optional[Redis] = None
    _redis_url: str = "redis://localhost:6379/0"
    
    @classmethod
    def initialize(cls, redis_url: Optional[str] = None) -> None:
        """Initialize Redis connection."""
        cls._redis_url = redis_url or os.getenv("REDIS_URL", "redis://localhost:6379/0")
    
    @classmethod
    async def get_client(cls) -> Redis:
        """Get or create Redis client instance."""
        if cls._client is None:
            cls._client = await redis.from_url(
                cls._redis_url,
                encoding="utf-8",
                decode_responses=True
            )
        return cls._client
    
    @classmethod
    async def publish_heartbeat(cls, heartbeat_id: str, timestamp: str, service_name: str) -> None:
        """Publish heartbeat message to Redis stream."""
        client = await cls.get_client()
        message = {
            "id": heartbeat_id,
            "timestamp": timestamp,
            "service_name": service_name
        }
        await client.xadd("heartbeat:stream", message)
    
    @classmethod
    async def read_stream(cls, stream_name: str, last_id: str = "0", count: int = 1):
        """Read messages from Redis stream."""
        client = await cls.get_client()
        messages = await client.xread({stream_name: last_id}, count=count, block=1000)
        return messages
    
    @classmethod
    async def test_connection(cls) -> bool:
        """Test Redis connection."""
        try:
            client = await cls.get_client()
            await client.ping()
            return True
        except Exception:
            return False
    
    @classmethod
    async def close(cls) -> None:
        """Close Redis connection."""
        if cls._client:
            await cls._client.close()
            cls._client = None

