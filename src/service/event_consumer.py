"""Event consumer base class with automatic offset tracking and replay.

This module provides a reusable concrete base class for consuming Redis streams with
automatic offset tracking, enabling event replay and zero data loss during service
failures.

Key Features:
    - Automatic offset loading from MongoDB on startup
    - Automatic offset saving after each processed message
    - Event replay from last processed message
    - Built-in idempotency checking hook
    - Error handling with automatic offset reload
    - Graceful shutdown

Design Pattern: Template Method + Singleton Background Service
    The base class implements the entire event consumption loop (concrete methods),
    while subclasses provide specific behavior by implementing abstract methods.
    
    Each subclass maintains its own class-level state (_task, _running), enabling
    multiple event consumer types to run simultaneously in one application.

Lifecycle:
    1. Service factory calls start() during app startup
    2. Consumer loads last offset from MongoDB (or "0" for first run)
    3. Subscribes to Redis stream starting from saved offset
    4. Processes each message via handle_stream_message()
    5. Saves offset after each successful processing
    6. Continues until stop() is called during shutdown

Usage Example:
    from service.event_consumer import EventConsumer
    
    class OrderConsumer(EventConsumer):
        @classmethod
        def get_consumer_id(cls) -> str:
            return "order-service"
        
        @classmethod
        def get_stream_name(cls) -> str:
            return "orders:stream"
        
        @classmethod
        async def handle_stream_message(cls, message_data: Dict[str, Any]) -> None:
            order = json.loads(message_data.get("order", "{}"))
            print(f"Processing order: {order['id']}")
            # ... business logic ...
    
    # In main.py:
    app = create_service(
        service_name="order-svc",
        background_services=[OrderConsumer],
        ...
    )

Idempotency Example:
    class TradingService(EventConsumer):
        @classmethod
        async def check_idempotency(cls, message_data: Dict[str, Any]) -> bool:
            # Check if already processed
            deal_id = extract_deal_id(message_data)
            existing = await MongoDBClient.find("trades", {"deal_id": deal_id}, limit=1)
            return len(existing) > 0  # Skip if trades already exist

Error Handling:
    The consumer automatically handles errors by:
    - Catching exceptions during message processing
    - Reloading the last saved offset from MongoDB
    - Retrying after a 1-second backoff
    - Never losing position in the stream

Based on:
    Extracted from src/trading_svc/engine.py (TradingService._trading_loop)
    Generalized for reuse across all event-driven microservices.
"""

from abc import ABC, abstractmethod
import asyncio
from typing import Dict, Any, Optional
from .datasources import MongoDBClient, RedisClient


class EventConsumer(ABC):
    """Concrete base class for consuming Redis streams with offset tracking and replay.
    
    This class provides a complete implementation of the event consumption pattern with
    persistent offset tracking. Subclasses only need to implement business logic for
    processing individual messages.
    
    The base class handles all infrastructure concerns:
        - Offset persistence and loading
        - Stream subscription and consumption
        - Error handling and retry logic
        - Graceful shutdown
        - Optional idempotency checking
    
    Conforms to the BackgroundService protocol, enabling integration with the service
    factory's lifecycle management.
    
    Class Attributes:
        _task: The asyncio.Task running the consumption loop (None when stopped)
        _running: Boolean flag indicating whether the consumer is active
    
    Abstract Methods (must implement):
        get_consumer_id(): Return unique consumer ID for offset tracking
        get_stream_name(): Return Redis stream name to consume
        handle_stream_message(): Process individual messages
    
    Optional Override:
        check_idempotency(): Return True if message already processed
    """
    
    # Class-level state (singleton pattern per subclass)
    # Each subclass gets its own _task and _running
    _task: Optional[asyncio.Task] = None
    _running: bool = False
    
    # === CONCRETE METHODS (BackgroundService protocol) ===
    
    @classmethod
    async def start(cls) -> None:
        """Start the event consumer.
        
        Begins the background consumption loop that processes events from the Redis
        stream. This method is idempotent - calling it multiple times will not create
        duplicate consumers.
        
        Called automatically by the service factory during FastAPI lifespan startup.
        
        Note:
            Returns immediately after starting the background task. The actual
            consumption happens asynchronously in _consumer_loop().
        """
        # Idempotency check - don't start if already running
        if cls._running:
            return
        
        # Start the consumer
        cls._running = True
        cls._task = asyncio.create_task(cls._consumer_loop())
    
    @classmethod
    async def stop(cls) -> None:
        """Stop the event consumer.
        
        Gracefully shuts down the consumption loop by:
            1. Setting the running flag to False (signals loop to exit)
            2. Cancelling the asyncio.Task
            3. Waiting for the task to complete (handles CancelledError)
        
        This ensures clean shutdown without leaving dangling tasks or losing position
        in the stream (last offset is already saved).
        
        Called automatically by the service factory during FastAPI lifespan shutdown.
        Idempotent - safe to call multiple times.
        """
        cls._running = False
        if cls._task:
            # Cancel the task (raises CancelledError in _consumer_loop)
            cls._task.cancel()
            try:
                # Wait for the task to finish cleaning up
                await cls._task
            except asyncio.CancelledError:
                # Expected when cancelling - not an error
                pass
    
    @classmethod
    def is_running(cls) -> bool:
        """Check if the event consumer is currently running.
        
        Returns:
            bool: True if processing events, False otherwise
        
        Note:
            Used by health check endpoints to report consumer status.
        """
        return cls._running
    
    # === CONCRETE LOOP IMPLEMENTATION ===
    
    @classmethod
    async def _consumer_loop(cls) -> None:
        """Main consumption loop with persistent offset tracking.
        
        This is the heart of the event consumer pattern. It implements:
            1. Load last processed offset from MongoDB (or "0" for first run)
            2. Subscribe to Redis stream starting from saved offset
            3. For each message:
               a. Check idempotency (skip if already processed)
               b. Process message via handle_stream_message()
               c. Save offset to MongoDB
            4. On error: reload offset and retry
            5. Continue until stopped
        
        Event Replay Design:
            By starting from the last saved offset (not "$" for new messages only),
            we ensure that messages published while the service was down are NOT lost.
            They will be replayed when the service restarts.
        
        Idempotency:
            The check_idempotency() hook allows subclasses to skip messages that were
            already processed (e.g., if offset wasn't saved due to crash). This prevents
            duplicate processing during replay.
        
        Error Handling:
            Exceptions during processing don't stop the consumer. The loop catches errors,
            reloads the offset from MongoDB, backs off briefly, and retries. This provides
            resilience against transient failures.
        
        Note:
            This is a private method (_prefix) - only called internally by start().
            Subclasses should NOT override this method.
        """
        # Load last processed offset from MongoDB (resume from where we left off)
        start_id = await MongoDBClient.load_consumer_offset(
            consumer_id=cls.get_consumer_id(),
            stream_name=cls.get_stream_name()
        ) or "0"  # Start from beginning if first run
        
        print(f"{cls.__name__} starting from message ID: {start_id}")
        
        while cls._running:
            try:
                # Subscribe to stream starting from saved offset
                # This async generator yields (message_id, message_data) tuples
                async for message_id, message_data in RedisClient.subscribe_stream(
                    stream_name=cls.get_stream_name(),
                    start_id=start_id,
                    block_ms=1000,  # Block up to 1 second waiting for messages
                    count=10,  # Process up to 10 messages per batch
                ):
                    # Check idempotency BEFORE processing
                    # This allows subclasses to skip already-processed messages
                    if await cls.check_idempotency(message_data):
                        print(f"{cls.__name__}: Message already processed, skipping")
                        # Save offset even for skipped messages to avoid re-checking
                        await cls._save_offset(message_id)
                        start_id = message_id
                        continue
                    
                    # Process the message (subclass implementation)
                    await cls.handle_stream_message(message_data)
                    
                    # Save offset after successful processing
                    # This ensures we resume from here on restart
                    await cls._save_offset(message_id)
                    
                    # Update start_id for next iteration
                    # (in case subscribe_stream breaks and restarts)
                    start_id = message_id
                    
            except asyncio.CancelledError:
                # Service is shutting down - exit loop cleanly
                break
                
            except Exception as exc:
                # Transient error - reload offset and retry
                print(f"{cls.__name__} error: {exc}")
                
                # CRITICAL: Reload offset before retry to avoid losing position
                loaded_offset = await MongoDBClient.load_consumer_offset(
                    consumer_id=cls.get_consumer_id(),
                    stream_name=cls.get_stream_name()
                )
                if loaded_offset:
                    start_id = loaded_offset
                
                # Back off briefly before retrying
                await asyncio.sleep(1.0)
    
    @classmethod
    async def _save_offset(cls, message_id: str) -> None:
        """Save the last processed message ID to MongoDB.
        
        This method persists the consumer's position in the stream, enabling
        event replay after restarts or failures.
        
        Args:
            message_id: Redis stream message ID (format: "timestamp-sequence")
        
        Note:
            Private method - only called internally by _consumer_loop().
        """
        await MongoDBClient.save_consumer_offset(
            consumer_id=cls.get_consumer_id(),
            stream_name=cls.get_stream_name(),
            message_id=message_id
        )
    
    # === ABSTRACT METHODS (subclass MUST implement) ===
    
    @classmethod
    @abstractmethod
    async def handle_stream_message(cls, message_data: Dict[str, Any]) -> None:
        """Process a single message from the stream.
        
        Subclasses MUST implement this method with their specific business logic.
        This method is called once per message after idempotency checking.
        
        Args:
            message_data: Message fields from Redis stream as a dictionary
                         Keys are field names, values are strings
        
        Example:
            @classmethod
            async def handle_stream_message(cls, message_data: Dict[str, Any]) -> None:
                event_type = message_data.get("event_type")
                if event_type == "ORDER_CREATED":
                    order_json = message_data.get("order", "{}")
                    order = json.loads(order_json)
                    await process_order(order)
        
        Note:
            This method should be idempotent when possible. If processing might fail
            partway through, implement check_idempotency() to skip re-processing.
        """
        pass
    
    @classmethod
    @abstractmethod
    def get_consumer_id(cls) -> str:
        """Return unique consumer ID for offset tracking.
        
        This ID is used as a key in MongoDB to store the consumer's last processed
        message ID. It should be unique per consumer type and stable across restarts.
        
        Returns:
            str: Unique consumer identifier
        
        Example:
            @classmethod
            def get_consumer_id(cls) -> str:
                return "trading-service"
        
        Note:
            Do NOT include instance-specific information (like pod name or random IDs).
            All instances of the same consumer should use the same consumer_id to
            share the offset.
        """
        pass
    
    @classmethod
    @abstractmethod
    def get_stream_name(cls) -> str:
        """Return Redis stream name to consume.
        
        This specifies which Redis stream this consumer should read from.
        
        Returns:
            str: Redis stream name
        
        Example:
            @classmethod
            def get_stream_name(cls) -> str:
                return "deals:stream"
        
        Note:
            Stream names should follow a consistent naming convention across the
            system (e.g., "{entity}:stream").
        """
        pass
    
    # === OPTIONAL OVERRIDE ===
    
    @classmethod
    async def check_idempotency(cls, message_data: Dict[str, Any]) -> bool:
        """Check if message was already processed (optional).
        
        Override this method to implement idempotency checking. This is called
        BEFORE handle_stream_message() to determine if the message should be skipped.
        
        Use cases:
            - Preventing duplicate processing during replay
            - Handling partial failures (message processed but offset not saved)
            - Supporting "at least once" delivery semantics
        
        Args:
            message_data: Message fields from Redis stream
        
        Returns:
            bool: True if already processed (skip message)
                  False if not processed (process message)
        
        Default Implementation:
            Returns False (always process). Override to implement custom logic.
        
        Example:
            @classmethod
            async def check_idempotency(cls, message_data: Dict[str, Any]) -> bool:
                # Extract entity ID from message
                deal_id = extract_deal_id(message_data)
                
                # Check if we already created trades for this deal
                existing = await MongoDBClient.find("trades", {"deal_id": deal_id}, limit=1)
                return len(existing) > 0  # Skip if trades exist
        
        Note:
            This check should be fast (e.g., indexed database lookup). Slow checks
            will impact throughput.
        """
        return False

