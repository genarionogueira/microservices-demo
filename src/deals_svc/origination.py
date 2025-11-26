import asyncio
import random
import json
from datetime import datetime
from typing import Optional

try:
    # Local development, when src is on PYTHONPATH
    from service.datasources import MongoDBClient, RedisClient
except ImportError:  # pragma: no cover - runtime fallback for Docker
    # Docker/runtime environment, where we import via the src package
    from src.service.datasources import MongoDBClient, RedisClient


class OriginationService:
    """Service for randomly generating and adding deals to the pipeline."""
    
    _task: Optional[asyncio.Task] = None
    _running: bool = False
    _interval: float = 5.0  # seconds
    
    # Sample borrower names for random generation
    BORROWER_NAMES = [
        "Acme Corporation",
        "TechStart Inc",
        "Global Industries",
        "Innovation Labs",
        "Enterprise Solutions",
        "Digital Ventures",
        "Future Systems",
        "Smart Business Co",
        "Advanced Technologies",
        "Prime Services LLC"
    ]
    
    @classmethod
    async def start(cls, interval: Optional[float] = None) -> None:
        """Start the origination service."""
        if cls._running:
            return
        
        if interval:
            cls._interval = interval
        
        cls._running = True
        cls._task = asyncio.create_task(cls._origination_loop())
    
    @classmethod
    async def stop(cls) -> None:
        """Stop the origination service."""
        cls._running = False
        if cls._task:
            cls._task.cancel()
            try:
                await cls._task
            except asyncio.CancelledError:
                pass
    
    @classmethod
    def _generate_random_deal(cls) -> dict:
        """Generate a random deal."""
        amount = random.uniform(10000, 1000000)
        borrower = random.choice(cls.BORROWER_NAMES)
        interest_rate = round(random.uniform(3.0, 12.0), 2)
        term_months = random.choice([12, 24, 36, 48, 60])
        now = datetime.utcnow().isoformat() + "Z"
        
        return {
            "amount": round(amount, 2),
            "borrower": borrower,
            "status": "pending",
            "interest_rate": interest_rate,
            "term_months": term_months,
            "created_at": now,
            "updated_at": now
        }
    
    @classmethod
    async def _origination_loop(cls) -> None:
        """Main origination loop that generates deals periodically."""
        while cls._running:
            try:
                # Generate random deal
                deal_data = cls._generate_random_deal()
                
                # Insert to MongoDB
                deal_id = await MongoDBClient.insert_one("deals", deal_data)
                deal_data["_id"] = deal_id
                
                # Publish ADD event to Redis stream
                await RedisClient.publish("deals:stream", {
                    "event_type": "ADD",
                    "deal": json.dumps(deal_data)
                })
                
                print(f"Generated new deal: {deal_id} - {deal_data['borrower']} - ${deal_data['amount']:,.2f}")
                
                await asyncio.sleep(cls._interval)
            except asyncio.CancelledError:
                break
            except Exception as e:
                # Log error but continue running
                print(f"Origination error: {e}")
                await asyncio.sleep(cls._interval)
    
    @classmethod
    def is_running(cls) -> bool:
        """Check if the origination service is running."""
        return cls._running

