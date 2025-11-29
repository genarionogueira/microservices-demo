"""Type definitions and interfaces for the service framework.

This module defines protocols (structural interfaces) that establish contracts for
various components in the microservices framework. Protocols enable duck typing with
type checking, allowing different implementations to work interchangeably as long as
they conform to the protocol's structure.

Key Concepts:
    - Protocols define behavior contracts without requiring explicit inheritance
    - @runtime_checkable allows isinstance() checks at runtime
    - Used for dependency injection and polymorphic service management
"""

from typing import Protocol, runtime_checkable


@runtime_checkable
class BackgroundService(Protocol):
    """Protocol for background services that can be managed by the framework.
    
    Background services are long-running tasks that execute alongside the main
    FastAPI application. They typically handle:
        - Periodic data generation (e.g., deal origination)
        - Event stream consumption (e.g., trade generation from deal events)
        - Heartbeat publishing for service discovery
        - Scheduled maintenance tasks
    
    The protocol enforces a consistent lifecycle management interface across all
    background services, enabling the service factory to start/stop them uniformly
    during application startup and shutdown.
    
    Lifecycle:
        1. Factory calls start() during FastAPI lifespan startup
        2. Service runs asynchronously (typically in an asyncio.Task)
        3. Factory calls stop() during FastAPI lifespan shutdown
        4. Service cleans up resources and terminates gracefully
    
    Example Implementation:
        class MyService:
            _task: Optional[asyncio.Task] = None
            _running: bool = False
            
            @classmethod
            async def start(cls) -> None:
                if cls._running:
                    return
                cls._running = True
                cls._task = asyncio.create_task(cls._service_loop())
            
            @classmethod
            async def stop(cls) -> None:
                cls._running = False
                if cls._task:
                    cls._task.cancel()
                    try:
                        await cls._task
                    except asyncio.CancelledError:
                        pass
            
            @classmethod
            def is_running(cls) -> bool:
                return cls._running
    """
    
    @classmethod
    async def start(cls, *args, **kwargs) -> None:
        """Start the background service.
        
        This method should:
            - Initialize any required state or connections
            - Create an asyncio.Task for the service's main loop
            - Set appropriate flags to track running state
            - Be idempotent (safe to call multiple times)
        
        Args:
            *args: Positional arguments for service initialization
            **kwargs: Keyword arguments for service configuration
        
        Note:
            Should not block - long-running work must be in a separate task
        """
        ...
    
    @classmethod
    async def stop(cls) -> None:
        """Stop the background service.
        
        This method should:
            - Signal the service to stop (set running flag to False)
            - Cancel any running asyncio.Task instances
            - Wait for tasks to complete (handling CancelledError)
            - Clean up resources gracefully
            - Be idempotent (safe to call multiple times)
        
        Note:
            Must handle asyncio.CancelledError appropriately to ensure clean shutdown
        """
        ...
    
    @classmethod
    def is_running(cls) -> bool:
        """Check if the background service is currently running.
        
        Returns:
            bool: True if the service is running, False otherwise
        
        Note:
            Used by health check endpoints to report service status
        """
        ...

