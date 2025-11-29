"""Async datasource clients for MongoDB and Redis.

This module provides high-level async clients for database operations across the
microservices. Both clients follow a singleton pattern where:
    - Connection details are configured once at startup
    - A single connection pool is shared across all requests
    - Methods are class-level (no instance creation needed)

Architecture:
    - MongoDBClient: Document storage (deals, trades, etc.)
    - RedisClient: Event streaming and pub/sub messaging
    - Both clients are lazy-initialized on first use
    - Connections are closed during application shutdown

Design Pattern: Singleton Connection Pool
    Instead of creating a new database connection for each request (expensive),
    we maintain a single connection pool per service. This provides:
        - Better performance (connection reuse)
        - Resource efficiency (limited number of connections)
        - Simplified management (one place to close connections)

Usage Pattern:
    # In resolvers, access via context:
    mongodb = context["mongodb"]
    deals = await mongodb.find("deals")
    
    # Or directly (if not in a resolver):
    MongoDBClient.initialize()
    deals = await MongoDBClient.find("deals")
"""

import asyncio
import os
import json
from datetime import datetime
from typing import Optional, Dict, Any, List, AsyncGenerator, Tuple
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase, AsyncIOMotorCollection
import redis.asyncio as redis
from redis.asyncio import Redis


class MongoDBClient:
    """Async MongoDB client for document storage operations.
    
    This class provides a high-level interface to MongoDB using Motor (async driver).
    It manages a singleton connection pool and provides convenient methods for common
    database operations like insert, find, update, and delete.
    
    Design Pattern: Singleton + Class Methods
        - All methods are classmethods (no instance creation)
        - Connection is initialized once and reused across requests
        - Lazy initialization: connection created on first use
        - Thread-safe in async context (Motor handles concurrency)
    
    Collections Used in This System:
        - "deals": Deal documents (loan applications)
        - "trades": Trade documents (fills against deals)
    
    Document ID Handling:
        MongoDB uses ObjectId for _id fields, but this system converts them to
        strings for JSON serialization and GraphQL compatibility. All methods
        that return documents automatically convert _id to string.
    
    Connection Configuration:
        - URL: Set via MONGODB_URL env var (default: mongodb://localhost:27017)
        - Database: Set via MONGODB_DATABASE env var (default: microservice_db)
        - Must call initialize() before first use (handled by service factory)
    
    Class Attributes:
        _client: Singleton Motor client instance (manages connection pool)
        _database: Database reference for the configured database
        _mongodb_url: Connection URL
        _database_name: Database name to use
    
    Example:
        # Initialize (typically in service startup)
        MongoDBClient.initialize(
            mongodb_url="mongodb://localhost:27017",
            database_name="myapp"
        )
        
        # Use in resolvers
        deal_data = {"amount": 10000, "borrower": "Acme Corp"}
        deal_id = await MongoDBClient.insert_one("deals", deal_data)
        
        all_deals = await MongoDBClient.find("deals")
        pending_deals = await MongoDBClient.find("deals", {"status": "pending"})
    """
    
    # Singleton connection state (shared across all requests)
    _client: Optional[AsyncIOMotorClient] = None
    _database: Optional[AsyncIOMotorDatabase] = None
    _mongodb_url: str = "mongodb://localhost:27017"
    _database_name: str = "microservice_db"
    
    @classmethod
    def initialize(cls, mongodb_url: Optional[str] = None, database_name: Optional[str] = None) -> None:
        """Initialize MongoDB connection configuration.
        
        This method must be called before any database operations. It sets the
        connection URL and database name, which will be used when the connection
        is established (lazy initialization).
        
        Args:
            mongodb_url: MongoDB connection string (e.g., "mongodb://host:port")
                        Falls back to MONGODB_URL env var, then default
            database_name: Name of the database to use
                          Falls back to MONGODB_DATABASE env var, then default
        
        Note:
            This does not create the connection immediately - that happens on first
            use via get_client(). Called automatically by the service factory during
            startup.
        
        Example:
            MongoDBClient.initialize(
                mongodb_url="mongodb://mongo:27017",
                database_name="production_db"
            )
        """
        cls._mongodb_url = mongodb_url or os.getenv("MONGODB_URL", "mongodb://localhost:27017")
        cls._database_name = database_name or os.getenv("MONGODB_DATABASE", "microservice_db")
    
    @classmethod
    async def get_client(cls) -> AsyncIOMotorClient:
        """Get or create the MongoDB client instance.
        
        Uses lazy initialization: creates the client on first call, then reuses it.
        The Motor client internally manages a connection pool for efficiency.
        
        Returns:
            AsyncIOMotorClient: The singleton MongoDB client instance
        
        Note:
            This method is async for consistency with the Motor API, but doesn't
            actually await anything. The connection happens lazily on first operation.
        """
        if cls._client is None:
            cls._client = AsyncIOMotorClient(cls._mongodb_url)
        return cls._client
    
    @classmethod
    async def get_database(cls) -> AsyncIOMotorDatabase:
        """Get the database instance for the configured database.
        
        Returns:
            AsyncIOMotorDatabase: Database handle for running queries
        
        Note:
            Calls get_client() internally, so will trigger lazy initialization
            if not already done.
        """
        if cls._database is None:
            client = await cls.get_client()
            cls._database = client[cls._database_name]
        return cls._database
    
    @classmethod
    async def get_collection(cls, collection_name: str) -> AsyncIOMotorCollection:
        """Get a collection handle for the specified collection name.
        
        Args:
            collection_name: Name of the collection (e.g., "deals", "trades")
        
        Returns:
            AsyncIOMotorCollection: Collection handle for running queries
        
        Note:
            Collections are created automatically when first written to.
            No need to explicitly create them.
        """
        database = await cls.get_database()
        return database[collection_name]
    
    @classmethod
    async def insert_one(cls, collection_name: str, data: Dict[str, Any]) -> str:
        """Insert a single document into a collection.
        
        Args:
            collection_name: Name of the collection to insert into
            data: Document data as a dictionary (will become one document)
        
        Returns:
            str: The inserted document's ID as a string
        
        Example:
            deal_data = {
                "amount": 50000,
                "borrower": "Acme Corp",
                "status": "pending"
            }
            deal_id = await MongoDBClient.insert_one("deals", deal_data)
            print(f"Created deal {deal_id}")
        
        Note:
            MongoDB automatically generates an _id (ObjectId) if not provided.
            The returned ID is converted to string for JSON compatibility.
        """
        collection = await cls.get_collection(collection_name)
        result = await collection.insert_one(data)
        return str(result.inserted_id)
    
    @classmethod
    async def find(cls, collection_name: str, filter_dict: Optional[Dict[str, Any]] = None, limit: Optional[int] = None) -> List[Dict[str, Any]]:
        """Find multiple documents matching a filter.
        
        Args:
            collection_name: Name of the collection to query
            filter_dict: MongoDB query filter (e.g., {"status": "pending"})
                        None or {} returns all documents
            limit: Maximum number of documents to return (None = no limit)
        
        Returns:
            List of documents as dictionaries, with _id converted to string
        
        Examples:
            # Find all deals
            all_deals = await MongoDBClient.find("deals")
            
            # Find pending deals
            pending = await MongoDBClient.find("deals", {"status": "pending"})
            
            # Find first 10 deals
            recent = await MongoDBClient.find("deals", limit=10)
        
        Note:
            ObjectId fields are automatically converted to strings for JSON
            serialization and GraphQL compatibility.
        """
        collection = await cls.get_collection(collection_name)
        filter_dict = filter_dict or {}
        cursor = collection.find(filter_dict)
        
        # Apply limit if specified
        if limit:
            documents = await cursor.to_list(length=limit)
        else:
            # Fetch all matching documents
            documents = await cursor.to_list(length=None)
        
        # Convert ObjectId to string for JSON serialization
        for doc in documents:
            if "_id" in doc:
                doc["_id"] = str(doc["_id"])
        
        return documents
    
    @classmethod
    async def find_one(cls, collection_name: str, filter_dict: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
        """Find a single document matching a filter.
        
        Args:
            collection_name: Name of the collection to query
            filter_dict: MongoDB query filter (e.g., {"borrower": "Acme"})
                        None or {} returns any document
        
        Returns:
            The first matching document as a dict, or None if no match
        
        Example:
            # Find a specific borrower's deal
            deal = await MongoDBClient.find_one("deals", {"borrower": "Acme Corp"})
            if deal:
                print(f"Found deal: {deal['_id']}")
        
        Note:
            If multiple documents match, only the first is returned.
            Use find() if you need all matches.
        """
        collection = await cls.get_collection(collection_name)
        filter_dict = filter_dict or {}
        doc = await collection.find_one(filter_dict)
        
        # Convert ObjectId to string
        if doc and "_id" in doc:
            doc["_id"] = str(doc["_id"])
        
        return doc
    
    @classmethod
    async def find_by_id(cls, collection_name: str, doc_id: str) -> Optional[Dict[str, Any]]:
        """Find a document by its MongoDB ObjectId.
        
        This is a convenience method for the common pattern of looking up a document
        by its _id field. Handles ObjectId conversion automatically.
        
        Args:
            collection_name: Name of the collection to query
            doc_id: The document ID as a string (hex representation of ObjectId)
        
        Returns:
            The document as a dict, or None if not found or invalid ID
        
        Example:
            deal = await MongoDBClient.find_by_id("deals", "507f1f77bcf86cd799439011")
            if deal:
                print(f"Deal amount: {deal['amount']}")
        
        Note:
            Returns None for invalid ObjectId strings (e.g., wrong length/format)
            rather than raising an exception. This makes error handling easier
            in GraphQL resolvers.
        """
        from bson import ObjectId
        try:
            collection = await cls.get_collection(collection_name)
            # Convert string ID to ObjectId for query
            doc = await collection.find_one({"_id": ObjectId(doc_id)})
            
            # Convert ObjectId back to string in result
            if doc and "_id" in doc:
                doc["_id"] = str(doc["_id"])
            
            return doc
        except Exception:
            # Invalid ObjectId format or other error
            return None
    
    @classmethod
    async def delete_one(cls, collection_name: str, filter_dict: Optional[Dict[str, Any]] = None) -> bool:
        """Delete a single document matching a filter.
        
        Args:
            collection_name: Name of the collection
            filter_dict: MongoDB query filter (e.g., {"status": "cancelled"})
                        None or {} deletes any document (use with caution!)
        
        Returns:
            bool: True if a document was deleted, False if no match found
        
        Example:
            deleted = await MongoDBClient.delete_one("deals", {"status": "cancelled"})
            if deleted:
                print("Deleted a cancelled deal")
        
        Warning:
            If multiple documents match, only the first is deleted.
            Use with specific filters to avoid unintended deletions.
        """
        collection = await cls.get_collection(collection_name)
        filter_dict = filter_dict or {}
        result = await collection.delete_one(filter_dict)
        return result.deleted_count > 0
    
    @classmethod
    async def delete_by_id(cls, collection_name: str, doc_id: str) -> bool:
        """Delete a document by its MongoDB ObjectId.
        
        Args:
            collection_name: Name of the collection
            doc_id: The document ID as a string
        
        Returns:
            bool: True if deleted, False if not found or invalid ID
        
        Example:
            success = await MongoDBClient.delete_by_id("deals", deal_id)
            if success:
                print("Deal deleted successfully")
        
        Note:
            Returns False (not an exception) for invalid ObjectId strings,
            making it safe to call with untrusted input.
        """
        from bson import ObjectId
        try:
            collection = await cls.get_collection(collection_name)
            result = await collection.delete_one({"_id": ObjectId(doc_id)})
            return result.deleted_count > 0
        except Exception:
            return False
    
    @classmethod
    async def update_one(cls, collection_name: str, filter_dict: Dict[str, Any], update_dict: Dict[str, Any]) -> bool:
        """Update a single document matching a filter.
        
        Uses MongoDB's $set operator to update specified fields without affecting
        other fields in the document.
        
        Args:
            collection_name: Name of the collection
            filter_dict: Query filter to find the document to update
            update_dict: Fields to update (uses $set internally)
        
        Returns:
            bool: True if a document was modified, False if no match or no change
        
        Example:
            updated = await MongoDBClient.update_one(
                "deals",
                {"_id": ObjectId(deal_id)},
                {"status": "approved", "updated_at": datetime.now()}
            )
            if updated:
                print("Deal status updated")
        
        Note:
            Returns False if the document exists but the update doesn't change
            anything (e.g., setting status to its current value).
        """
        from bson import UpdateOne
        collection = await cls.get_collection(collection_name)
        # Use $set to update only specified fields
        result = await collection.update_one(filter_dict, {"$set": update_dict})
        return result.modified_count > 0
    
    @classmethod
    async def test_connection(cls) -> bool:
        """Test MongoDB connectivity.
        
        Sends a ping command to the MongoDB server to verify the connection
        is working. Used by health check endpoints to report database status.
        
        Returns:
            bool: True if connection is healthy, False otherwise
        
        Example:
            if await MongoDBClient.test_connection():
                print("MongoDB is connected")
        
        Note:
            This is lightweight and safe to call frequently (e.g., in health checks).
        """
        try:
            client = await cls.get_client()
            # Ping the admin database to verify connection
            await client.admin.command('ping')
            return True
        except Exception:
            return False
    
    @classmethod
    async def close(cls) -> None:
        """Close the MongoDB connection and clean up resources.
        
        Closes the Motor client and resets the singleton state. Should be called
        during application shutdown to ensure clean cleanup.
        
        Note:
            Called automatically by the service factory during FastAPI lifespan
            shutdown. Idempotent - safe to call multiple times.
        
        Example:
            await MongoDBClient.close()
        """
        if cls._client:
            cls._client.close()
            cls._client = None
            cls._database = None
    
    @classmethod
    async def save_consumer_offset(
        cls,
        consumer_id: str,
        stream_name: str,
        message_id: str
    ) -> None:
        """Save the last processed message ID for a consumer.
        
        This method persists the offset (last processed message ID) for a consumer
        to MongoDB. This enables event replay - when a service restarts, it can
        resume processing from where it left off rather than losing messages.
        
        Args:
            consumer_id: Unique identifier for the consumer (e.g., "trading-service")
            stream_name: Name of the Redis stream (e.g., "deals:stream")
            message_id: Redis Stream message ID (format: "timestamp-sequence")
        
        Example:
            await MongoDBClient.save_consumer_offset(
                consumer_id="trading-service",
                stream_name="deals:stream",
                message_id="1234567890-0"
            )
        
        Note:
            Uses upsert=True, so it creates or updates the offset record.
        """
        collection = await cls.get_collection("consumer_offsets")
        await collection.update_one(
            {"consumer_id": consumer_id, "stream_name": stream_name},
            {"$set": {
                "last_message_id": message_id,
                "updated_at": datetime.utcnow().isoformat() + "Z"
            }},
            upsert=True
        )
    
    @classmethod
    async def load_consumer_offset(
        cls,
        consumer_id: str,
        stream_name: str
    ) -> Optional[str]:
        """Load the last processed message ID for a consumer.
        
        Retrieves the persisted offset for a consumer, allowing it to resume
        event processing from where it left off after a restart.
        
        Args:
            consumer_id: Unique identifier for the consumer (e.g., "trading-service")
            stream_name: Name of the Redis stream (e.g., "deals:stream")
        
        Returns:
            str: The last processed message ID, or None if no offset found
        
        Example:
            offset = await MongoDBClient.load_consumer_offset(
                consumer_id="trading-service",
                stream_name="deals:stream"
            )
            start_id = offset or "0"  # Start from beginning if no offset
        
        Note:
            Returns None on first run (no offset exists yet).
        """
        collection = await cls.get_collection("consumer_offsets")
        doc = await collection.find_one({
            "consumer_id": consumer_id,
            "stream_name": stream_name
        })
        return doc.get("last_message_id") if doc else None


class RedisClient:
    """Async Redis client for event streaming and pub/sub messaging.
    
    This class provides a high-level interface to Redis, specifically focused on
    Redis Streams for event-driven communication between microservices. It enables:
        - Publishing events (e.g., deal created, trade filled)
        - Subscribing to event streams with replay capability
        - Heartbeat publishing for service discovery
    
    Design Pattern: Event Streaming with Redis Streams
        Redis Streams provide a durable, ordered log of events similar to Apache
        Kafka but lighter-weight. Key features:
            - Events persist in Redis (can be replayed)
            - Multiple consumers can read the same stream
            - Each event has a unique ID (timestamp-sequence)
            - Blocking reads for real-time event processing
    
    Streams Used in This System:
        - "deals:stream": Deal lifecycle events (ADD, UPDATE, DELETE)
        - "heartbeat:stream": Service health heartbeats
    
    Connection Configuration:
        - URL: Set via REDIS_URL env var (default: redis://localhost:6379/0)
        - Must call initialize() before first use (handled by service factory)
    
    Class Attributes:
        _client: Singleton Redis client instance (manages connection pool)
        _redis_url: Connection URL
    
    Example:
        # Initialize (typically in service startup)
        RedisClient.initialize(redis_url="redis://redis:6379/0")
        
        # Publish an event
        await RedisClient.publish("deals:stream", {
            "event_type": "ADD",
            "deal": json.dumps(deal_data)
        })
        
        # Subscribe to events
        async for msg_id, msg_data in RedisClient.subscribe_stream("deals:stream"):
            print(f"Received event: {msg_data}")
    """
    
    # Singleton connection state
    _client: Optional[Redis] = None
    _redis_url: str = "redis://localhost:6379/0"
    
    @classmethod
    def initialize(cls, redis_url: Optional[str] = None) -> None:
        """Initialize Redis connection configuration.
        
        Args:
            redis_url: Redis connection URL (e.g., "redis://host:port/db")
                      Falls back to REDIS_URL env var, then default
        
        Note:
            Like MongoDB, this doesn't create the connection immediately - that
            happens on first use. Called automatically by the service factory.
        
        Example:
            RedisClient.initialize(redis_url="redis://redis:6379/0")
        """
        cls._redis_url = redis_url or os.getenv("REDIS_URL", "redis://localhost:6379/0")
    
    @classmethod
    async def get_client(cls) -> Redis:
        """Get or create the Redis client instance.
        
        Uses lazy initialization and configures the client for string operations:
            - encoding="utf-8": Handle text data
            - decode_responses=True: Return strings instead of bytes
        
        Returns:
            Redis: The singleton Redis client instance
        
        Note:
            The client manages a connection pool internally for efficiency.
        """
        if cls._client is None:
            cls._client = await redis.from_url(
                cls._redis_url,
                encoding="utf-8",
                decode_responses=True  # Return strings, not bytes
            )
        return cls._client
    
    @classmethod
    async def xadd(cls, stream_name: str, message: Dict[str, str]) -> str:
        """Add a message to a Redis stream (low-level method).
        
        This is a thin wrapper around Redis XADD command. For most use cases,
        prefer the publish() method which handles encoding automatically.
        
        Args:
            stream_name: Name of the Redis stream
            message: Dictionary of string key-value pairs
        
        Returns:
            str: The message ID assigned by Redis (format: "timestamp-sequence")
        
        Example:
            msg_id = await RedisClient.xadd("events", {"type": "test", "data": "value"})
            print(f"Published with ID: {msg_id}")
        """
        client = await cls.get_client()
        message_id = await client.xadd(stream_name, message)
        return message_id
    
    @classmethod
    async def xread(cls, streams: Dict[str, str], count: int = 1, block: int = 1000):
        """Read messages from Redis streams (low-level method).
        
        This is a thin wrapper around Redis XREAD command. For most use cases,
        prefer the subscribe_stream() async generator which is easier to use.
        
        Args:
            streams: Dictionary mapping stream names to start IDs
            count: Maximum number of messages to read per stream
            block: Block timeout in milliseconds (0 = non-blocking)
        
        Returns:
            List of (stream_name, messages) tuples
        
        Example:
            messages = await RedisClient.xread({"deals:stream": "$"}, count=10)
        """
        client = await cls.get_client()
        messages = await client.xread(streams, count=count, block=block)
        return messages
    
    @classmethod
    async def publish(cls, stream_name: str, data: Dict[str, Any]) -> str:
        """Publish an event to a Redis stream with automatic encoding.
        
        This is the preferred method for publishing events. It handles:
            - JSON encoding of complex values (dicts, lists)
            - String conversion of primitive values
            - Consistent message format
        
        Args:
            stream_name: Name of the Redis stream (e.g., "deals:stream")
            data: Event data as a dictionary (values can be any JSON-serializable type)
        
        Returns:
            str: The message ID assigned by Redis
        
        Example:
            await RedisClient.publish("deals:stream", {
                "event_type": "ADD",
                "deal": json.dumps(deal_data)  # Pre-encode complex objects
            })
        
        Note:
            Dict and list values are JSON-encoded automatically. For complex
            objects (like Pydantic models), convert to dict first.
        """
        client = await cls.get_client()
        
        # Encode message values for Redis (which expects strings)
        encoded_message = {}
        for key, value in data.items():
            if isinstance(value, (dict, list)):
                # JSON encode complex types
                encoded_message[key] = json.dumps(value)
            else:
                # Convert primitives to string
                encoded_message[key] = str(value)
        
        # Publish to stream
        message_id = await client.xadd(stream_name, encoded_message)
        return message_id
    
    @classmethod
    async def publish_heartbeat(cls, heartbeat_id: str, timestamp: str, service_name: str) -> None:
        """Publish a heartbeat message to the heartbeat stream.
        
        This is a specialized method for the heartbeat service. Publishes a
        standardized heartbeat message format.
        
        Args:
            heartbeat_id: Unique ID for this heartbeat (UUID)
            timestamp: ISO 8601 timestamp with UTC timezone
            service_name: Name of the service publishing the heartbeat
        
        Example:
            await RedisClient.publish_heartbeat(
                heartbeat_id=str(uuid.uuid4()),
                timestamp=datetime.utcnow().isoformat() + "Z",
                service_name="deals-svc"
            )
        
        Note:
            Called automatically by HeartbeatService every second.
        """
        message = {
            "id": heartbeat_id,
            "timestamp": timestamp,
            "service_name": service_name
        }
        await cls.xadd("heartbeat:stream", message)
    
    @classmethod
    async def test_connection(cls) -> bool:
        """Test Redis connectivity.
        
        Sends a ping command to the Redis server to verify the connection
        is working. Used by health check endpoints to report database status.
        
        Returns:
            bool: True if connection is healthy, False otherwise
        
        Example:
            if await RedisClient.test_connection():
                print("Redis is connected")
        
        Note:
            This is lightweight and safe to call frequently (e.g., in health checks).
        """
        try:
            client = await cls.get_client()
            await client.ping()
            return True
        except Exception:
            return False
    
    @classmethod
    async def close(cls) -> None:
        """Close the Redis connection and clean up resources.
        
        Closes the Redis client and resets the singleton state. Should be called
        during application shutdown to ensure clean cleanup.
        
        Note:
            Called automatically by the service factory during FastAPI lifespan
            shutdown. Idempotent - safe to call multiple times.
        
        Example:
            await RedisClient.close()
        """
        if cls._client:
            await cls._client.close()
            cls._client = None

    @classmethod
    async def subscribe_stream(
        cls,
        stream_name: str,
        start_id: str = "$",
        block_ms: int = 1000,
        count: int = 10,
    ) -> AsyncGenerator[Tuple[str, Dict[str, str]], None]:
        """Consume a Redis stream as an async generator with replay support.
        
        This is the primary method for subscribing to event streams. It provides:
            - Async iteration (use "async for" to process events)
            - Replay capability (can start from any message ID)
            - Automatic reconnection on transient errors
            - Graceful cancellation handling
        
        The generator runs indefinitely until cancelled (e.g., during shutdown).
        It uses Redis XREAD with blocking to efficiently wait for new messages
        without busy-polling.
        
        Args:
            stream_name: Name of the Redis stream to consume (e.g., "deals:stream")
            start_id: Where to start reading from:
                     - "$" = only new messages (default)
                     - "0" = replay entire stream from beginning
                     - "1234567890-0" = start after this specific message ID
            block_ms: How long to block waiting for new messages (milliseconds)
                     - 1000 (default) = wait up to 1 second per XREAD
                     - 0 = non-blocking (returns immediately if no messages)
            count: Maximum number of messages to read per XREAD call
                  Higher values = better throughput, higher latency
        
        Yields:
            Tuples of (message_id, message_data) where:
                - message_id: Redis-assigned ID (format: "timestamp-sequence")
                - message_data: Dictionary of message fields
        
        Example - Subscribe to Deal Events:
            async for msg_id, msg_data in RedisClient.subscribe_stream("deals:stream"):
                event_type = msg_data.get("event_type")
                deal_json = msg_data.get("deal")
                if event_type == "ADD":
                    # Process new deal
                    deal = json.loads(deal_json)
                    await handle_new_deal(deal)
        
        Example - Replay from Beginning:
            # Replay all events, then continue with new ones
            async for msg_id, msg_data in RedisClient.subscribe_stream(
                "deals:stream",
                start_id="0"  # Start from beginning
            ):
                process_event(msg_data)
        
        Error Handling:
            - CancelledError: Propagated for clean shutdown
            - Other exceptions: Logged and retried after 1 second
            - Transient Redis errors don't stop the subscription
        
        Design Decision - Infinite Loop:
            The generator runs forever by design. Services that subscribe to
            streams typically want to process events continuously until shutdown.
            To stop, cancel the task running the subscription.
        
        Note:
            The last_id tracking ensures no messages are lost. Each message ID
            is used as the start point for the next XREAD, maintaining position
            in the stream.
        """
        # Track our position in the stream
        last_id = start_id

        # Run indefinitely until cancelled
        while True:
            try:
                client = await cls.get_client()
                
                # Read messages from the stream
                # XREAD returns entries with IDs strictly greater than last_id
                messages = await client.xread(
                    {stream_name: last_id},
                    count=count,
                    block=block_ms,
                )

                # No messages available (only happens with blocking enabled)
                if not messages:
                    # Avoid busy-spinning in non-blocking mode
                    if block_ms == 0:
                        await asyncio.sleep(0.1)
                    continue

                # Process messages from the stream
                for _stream, stream_messages in messages:
                    for message_id, message_data in stream_messages:
                        # Update our position for next XREAD
                        last_id = message_id
                        
                        # Yield to consumer (subscription handler)
                        yield message_id, message_data

            except asyncio.CancelledError:
                # Service is shutting down - exit cleanly
                # Don't catch this - let it propagate for proper shutdown
                raise
                
            except Exception as exc:
                # Transient error (Redis unavailable, network issue, etc.)
                # Log the error but keep trying - don't kill the service
                print(f"RedisClient.subscribe_stream error: {exc}")
                
                # Back off briefly before retrying
                await asyncio.sleep(1)

