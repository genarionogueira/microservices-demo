"""Type definitions and interfaces for the service framework."""

from typing import Protocol, runtime_checkable


@runtime_checkable
class BackgroundService(Protocol):
    """Protocol for background services that can be managed by the framework."""
    
    @classmethod
    async def start(cls, *args, **kwargs) -> None:
        """Start the background service."""
        ...
    
    @classmethod
    async def stop(cls) -> None:
        """Stop the background service."""
        ...
    
    @classmethod
    def is_running(cls) -> bool:
        """Check if the background service is running."""
        ...

