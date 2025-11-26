import os
from typing import Optional, Dict, Any
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase, AsyncIOMotorCollection


class MongoDBClient:
    """Async MongoDB client for storage operations."""
    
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
    async def insert_test_data(cls, collection_name: str, data: Dict[str, Any]) -> str:
        """Insert test data into collection."""
        collection = await cls.get_collection(collection_name)
        result = await collection.insert_one(data)
        return str(result.inserted_id)
    
    @classmethod
    async def find_test_data(cls, collection_name: str, filter_dict: Optional[Dict[str, Any]] = None) -> list:
        """Find test data from collection."""
        collection = await cls.get_collection(collection_name)
        filter_dict = filter_dict or {}
        cursor = collection.find(filter_dict)
        documents = await cursor.to_list(length=100)
        # Convert ObjectId to string for JSON serialization
        for doc in documents:
            doc["_id"] = str(doc["_id"])
        return documents
    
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

