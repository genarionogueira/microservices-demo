"""Generic heartbeat service for the service framework."""

import asyncio
import uuid
from datetime import datetime
from typing import Optional
from .datasources import RedisClient


class HeartbeatService:
    """Service for publishing heartbeat messages to Redis stream."""
    
    _task: Optional[asyncio.Task] = None
    _running: bool = False
    _service_name: str = "service"
    
    @classmethod
    async def start(cls, service_name: Optional[str] = None) -> None:
        """Start the heartbeat service."""
        if cls._running:
            return
        
        if service_name:
            cls._service_name = service_name
        
        cls._running = True
        cls._task = asyncio.create_task(cls._heartbeat_loop())
    
    @classmethod
    async def stop(cls) -> None:
        """Stop the heartbeat service."""
        cls._running = False
        if cls._task:
            cls._task.cancel()
            try:
                await cls._task
            except asyncio.CancelledError:
                pass
    
    @classmethod
    async def _heartbeat_loop(cls) -> None:
        """Main heartbeat loop that publishes every second."""
        while cls._running:
            try:
                heartbeat_id = str(uuid.uuid4())
                timestamp = datetime.utcnow().isoformat() + "Z"
                
                await RedisClient.publish_heartbeat(
                    heartbeat_id=heartbeat_id,
                    timestamp=timestamp,
                    service_name=cls._service_name
                )
                
                await asyncio.sleep(1)
            except asyncio.CancelledError:
                break
            except Exception as e:
                # Log error but continue running
                print(f"Heartbeat error: {e}")
                await asyncio.sleep(1)
    
    @classmethod
    def is_running(cls) -> bool:
        """Check if the heartbeat service is running."""
        return cls._running

