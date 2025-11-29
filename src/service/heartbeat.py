"""Heartbeat service for service health monitoring and discovery.

This module implements a heartbeat mechanism that allows services to announce their
presence and health status to other services in the system. Each service periodically
publishes heartbeat messages to a Redis stream, enabling:
    - Service discovery (what services are running?)
    - Health monitoring (is a service still alive?)
    - Debugging and observability (when did a service last respond?)

Architecture:
    - Each service runs one heartbeat service as a background task
    - Publishes to a shared "heartbeat:stream" Redis stream
    - Messages include service name, timestamp, and unique ID
    - Runs every 1 second for near-real-time health updates

Use Cases:
    - API Gateway can check which subgraphs are available
    - Monitoring tools can track service uptime
    - Load balancers can route traffic to healthy instances
    - Administrators can debug service connectivity issues
"""

import asyncio
import uuid
from datetime import datetime
from typing import Optional
from .datasources import RedisClient


class HeartbeatService:
    """Background service that publishes periodic heartbeat messages.
    
    This service runs continuously in the background, publishing a heartbeat message
    to Redis every second. Each heartbeat includes:
        - Service name (e.g., "deals-svc", "trading-svc")
        - Timestamp (ISO 8601 format with UTC timezone)
        - Unique message ID (UUID v4)
    
    The heartbeat pattern provides a lightweight way to monitor service health without
    requiring complex health check protocols. If heartbeats stop, the service is
    likely experiencing issues.
    
    Design Pattern: Singleton Background Service
        Uses class-level state to ensure only one heartbeat loop runs per service.
        Multiple calls to start() are idempotent and won't create duplicate tasks.
    
    Lifecycle:
        1. Service factory calls start(service_name="my-svc") during startup
        2. Heartbeat loop begins publishing messages every second
        3. Continues until stop() is called during shutdown
        4. Gracefully handles cancellation and exceptions
    
    Class Attributes:
        _task: The asyncio.Task running the heartbeat loop (None when stopped)
        _running: Boolean flag indicating whether the service is active
        _service_name: Name of the service publishing heartbeats
    
    Example Heartbeat Message:
        {
            "id": "550e8400-e29b-41d4-a716-446655440000",
            "timestamp": "2025-11-28T10:30:45.123456Z",
            "service_name": "deals-svc"
        }
    """
    
    # Class-level state (singleton pattern)
    _task: Optional[asyncio.Task] = None
    _running: bool = False
    _service_name: str = "service"
    
    @classmethod
    async def start(cls, service_name: Optional[str] = None) -> None:
        """Start the heartbeat service.
        
        Begins publishing heartbeat messages to Redis every second. This method is
        idempotent - calling it multiple times will not create duplicate heartbeat
        loops.
        
        Args:
            service_name: Name of the service (e.g., "deals-svc"). This name will
                         appear in all heartbeat messages for service identification.
        
        Note:
            Called automatically by the service factory during FastAPI lifespan startup.
            Should not be called directly unless you're managing the lifecycle manually.
        
        Example:
            await HeartbeatService.start(service_name="my-service")
        """
        # Idempotency check - prevent multiple heartbeat loops
        if cls._running:
            return
        
        # Store service name for inclusion in heartbeat messages
        if service_name:
            cls._service_name = service_name
        
        # Start the service and create the background task
        cls._running = True
        cls._task = asyncio.create_task(cls._heartbeat_loop())
    
    @classmethod
    async def stop(cls) -> None:
        """Stop the heartbeat service.
        
        Gracefully shuts down the heartbeat loop by:
            1. Setting the running flag to False (signals loop to exit)
            2. Cancelling the asyncio.Task
            3. Waiting for the task to complete (handles CancelledError)
        
        This ensures clean shutdown without leaving dangling tasks or corrupted state.
        
        Note:
            Called automatically by the service factory during FastAPI lifespan shutdown.
            Safe to call multiple times (idempotent).
        
        Example:
            await HeartbeatService.stop()
        """
        cls._running = False
        if cls._task:
            # Cancel the task (raises CancelledError in the heartbeat loop)
            cls._task.cancel()
            try:
                # Wait for the task to finish cleaning up
                await cls._task
            except asyncio.CancelledError:
                # Expected when cancelling - not an error
                pass
    
    @classmethod
    async def _heartbeat_loop(cls) -> None:
        """Main heartbeat loop that publishes messages every second.
        
        This is the core implementation of the heartbeat mechanism. It runs in a
        continuous loop, publishing heartbeat messages at 1-second intervals until
        the service is stopped.
        
        Error Handling:
            - CancelledError: Breaks the loop cleanly (expected during shutdown)
            - Other exceptions: Logged but don't stop the heartbeat (resilience)
        
        Design Decision - Exception Handling:
            We catch and log all exceptions (except CancelledError) to keep the
            heartbeat running even if Redis is temporarily unavailable. This prevents
            cascading failures where a Redis hiccup kills the entire service.
        
        Note:
            This is a private method (_prefix) - only called internally by start().
        """
        while cls._running:
            try:
                # Generate unique ID for this heartbeat message
                heartbeat_id = str(uuid.uuid4())
                
                # Create timestamp in ISO 8601 format with explicit UTC timezone
                timestamp = datetime.utcnow().isoformat() + "Z"
                
                # Publish to the shared heartbeat stream
                await RedisClient.publish_heartbeat(
                    heartbeat_id=heartbeat_id,
                    timestamp=timestamp,
                    service_name=cls._service_name
                )
                
                # Wait 1 second before next heartbeat
                await asyncio.sleep(1)
                
            except asyncio.CancelledError:
                # Service is shutting down - exit loop cleanly
                break
            except Exception as e:
                # Redis or network error - log but keep running
                # This ensures temporary Redis unavailability doesn't kill the service
                print(f"Heartbeat error: {e}")
                await asyncio.sleep(1)
    
    @classmethod
    def is_running(cls) -> bool:
        """Check if the heartbeat service is currently running.
        
        Returns:
            bool: True if heartbeats are being published, False otherwise
        
        Note:
            Used by the health check endpoint to include heartbeat status in the
            overall service health report.
        
        Example:
            if HeartbeatService.is_running():
                print("Heartbeat is active")
        """
        return cls._running

