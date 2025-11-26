"""Generic MongoDB and Redis client classes for the service framework."""

import os
import json
from typing import Optional, Dict, Any, List
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase, AsyncIOMotorCollection
import redis.asyncio as redis
from redis.asyncio import Redis


class MongoDBClient:
    """Generic async MongoDB client for storage operations."""
    
    _client: Optional[AsyncIOMotorClient] = None
    _database: Optional[AsyncIOMotorDatabase] = None
    _mongodb_url: str = "mongodb://localhost:27017"
    _database_name: str = "microservice_db"
    
    @classmethod
    def initialize(cls, mongodb_url: Optional[str] = None, database_name: Optional[str] = None) -> None:
        """Initialize MongoDB connection."""
        cls._mongodb_url = mongodb_url or os.getenv("MONGODB_URL", "mongodb://localhost:27017")
        cls._database_name = database_name or os.getenv("MONGODB_DATABASE", "microservice_db")
    
    @classmethod
    async def get_client(cls) -> AsyncIOMotorClient:
        """Get or create MongoDB client instance."""
        if cls._client is None:
            cls._client = AsyncIOMotorClient(cls._mongodb_url)
        return cls._client
    
    @classmethod
    async def get_database(cls) -> AsyncIOMotorDatabase:
        """Get database instance."""
        if cls._database is None:
            client = await cls.get_client()
            cls._database = client[cls._database_name]
        return cls._database
    
    @classmethod
    async def get_collection(cls, collection_name: str) -> AsyncIOMotorCollection:
        """Get collection instance."""
        database = await cls.get_database()
        return database[collection_name]
    
    @classmethod
    async def insert_one(cls, collection_name: str, data: Dict[str, Any]) -> str:
        """Insert one document into a collection."""
        collection = await cls.get_collection(collection_name)
        result = await collection.insert_one(data)
        return str(result.inserted_id)
    
    @classmethod
    async def find(cls, collection_name: str, filter_dict: Optional[Dict[str, Any]] = None, limit: Optional[int] = None) -> List[Dict[str, Any]]:
        """Find documents from a collection."""
        collection = await cls.get_collection(collection_name)
        filter_dict = filter_dict or {}
        cursor = collection.find(filter_dict)
        if limit:
            documents = await cursor.to_list(length=limit)
        else:
            documents = await cursor.to_list(length=None)
        # Convert ObjectId to string for JSON serialization
        for doc in documents:
            if "_id" in doc:
                doc["_id"] = str(doc["_id"])
        return documents
    
    @classmethod
    async def find_one(cls, collection_name: str, filter_dict: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
        """Find one document from a collection."""
        collection = await cls.get_collection(collection_name)
        filter_dict = filter_dict or {}
        doc = await collection.find_one(filter_dict)
        if doc and "_id" in doc:
            doc["_id"] = str(doc["_id"])
        return doc
    
    @classmethod
    async def find_by_id(cls, collection_name: str, doc_id: str) -> Optional[Dict[str, Any]]:
        """Find a document by its ID."""
        from bson import ObjectId
        try:
            collection = await cls.get_collection(collection_name)
            doc = await collection.find_one({"_id": ObjectId(doc_id)})
            if doc and "_id" in doc:
                doc["_id"] = str(doc["_id"])
            return doc
        except Exception:
            return None
    
    @classmethod
    async def delete_one(cls, collection_name: str, filter_dict: Optional[Dict[str, Any]] = None) -> bool:
        """Delete one document from a collection."""
        collection = await cls.get_collection(collection_name)
        filter_dict = filter_dict or {}
        result = await collection.delete_one(filter_dict)
        return result.deleted_count > 0
    
    @classmethod
    async def delete_by_id(cls, collection_name: str, doc_id: str) -> bool:
        """Delete a document by its ID."""
        from bson import ObjectId
        try:
            collection = await cls.get_collection(collection_name)
            result = await collection.delete_one({"_id": ObjectId(doc_id)})
            return result.deleted_count > 0
        except Exception:
            return False
    
    @classmethod
    async def update_one(cls, collection_name: str, filter_dict: Dict[str, Any], update_dict: Dict[str, Any]) -> bool:
        """Update one document in a collection."""
        from bson import UpdateOne
        collection = await cls.get_collection(collection_name)
        result = await collection.update_one(filter_dict, {"$set": update_dict})
        return result.modified_count > 0
    
    @classmethod
    async def test_connection(cls) -> bool:
        """Test MongoDB connection."""
        try:
            client = await cls.get_client()
            await client.admin.command('ping')
            return True
        except Exception:
            return False
    
    @classmethod
    async def close(cls) -> None:
        """Close MongoDB connection."""
        if cls._client:
            cls._client.close()
            cls._client = None
            cls._database = None


class RedisClient:
    """Generic async Redis client for stream operations."""
    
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
    async def xadd(cls, stream_name: str, message: Dict[str, str]) -> str:
        """Add a message to a Redis stream."""
        client = await cls.get_client()
        message_id = await client.xadd(stream_name, message)
        return message_id
    
    @classmethod
    async def xread(cls, streams: Dict[str, str], count: int = 1, block: int = 1000):
        """Read messages from Redis streams."""
        client = await cls.get_client()
        messages = await client.xread(streams, count=count, block=block)
        return messages
    
    @classmethod
    async def publish(cls, stream_name: str, data: Dict[str, Any]) -> str:
        """Publish data to a Redis stream (convenience method that JSON-encodes values)."""
        client = await cls.get_client()
        # JSON encode any non-string values
        encoded_message = {}
        for key, value in data.items():
            if isinstance(value, (dict, list)):
                encoded_message[key] = json.dumps(value)
            else:
                encoded_message[key] = str(value)
        message_id = await client.xadd(stream_name, encoded_message)
        return message_id
    
    @classmethod
    async def publish_heartbeat(cls, heartbeat_id: str, timestamp: str, service_name: str) -> None:
        """Publish heartbeat message to Redis stream."""
        message = {
            "id": heartbeat_id,
            "timestamp": timestamp,
            "service_name": service_name
        }
        await cls.xadd("heartbeat:stream", message)
    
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

