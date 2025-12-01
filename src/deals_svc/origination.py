"""Automatic deal origination service for demonstration purposes.

This module implements a background service that automatically generates random
deals and adds them to the pipeline. This simulates a real-world scenario where
deals flow into the system from various sources (sales team, API, partners, etc.).

Purpose:
    - Demonstrate the system's ability to handle continuous deal flow
    - Provide realistic data for testing and demos
    - Show event streaming patterns (deals → trades)
    - Enable observability without manual data entry

In a Production System:
    This would be replaced with actual deal origination sources:
        - REST API endpoints for manual deal entry
        - Integration with CRM systems (Salesforce, etc.)
        - Webhook receivers for partner integrations
        - File importers for bulk uploads

Design Pattern: Background Service with Timed Loop
    Runs continuously in the background, generating deals at regular intervals.
    Follows the BackgroundService protocol for lifecycle management.
"""

import asyncio
import random
import json
from datetime import datetime
from typing import Optional

try:
    # Local development import path
    from service.datasources import MongoDBClient, RedisClient
except ImportError:  # pragma: no cover - runtime fallback for Docker
    # Docker/runtime environment import path
    from src.service.datasources import MongoDBClient, RedisClient


def generate_random_deal_data() -> dict:
    """Generate random deal data for demonstration.
    
    Creates realistic-looking deal data with randomized:
        - Loan amounts ($10K - $1M)
        - Borrower names (from BORROWER_NAMES pool)
        - Interest rates (3% - 12%)
        - Loan terms (12, 24, 36, 48, or 60 months)
        - Timestamps (current UTC time)
    
    Returns:
        Dictionary with all required deal fields
    
    Design Decision - Random Ranges:
        The ranges are chosen to create realistic demo data:
            - Amounts: Typical small-to-medium business loans
            - Interest rates: Reasonable commercial loan rates
            - Terms: Standard loan durations
    
    Note:
        This is a pure function with no side effects, making it easy to test
        and reuse across different contexts (background service, manual mutation).
    """
    # Sample company names for realistic demo data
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
    
    # Generate random financial terms within realistic ranges
    amount = random.uniform(10000, 1000000)  # $10K to $1M
    borrower = random.choice(BORROWER_NAMES)
    interest_rate = round(random.uniform(3.0, 12.0), 2)  # 3% to 12%
    term_months = random.choice([12, 24, 36, 48, 60])  # 1-5 years
    
    # Generate timestamp in ISO 8601 format with explicit UTC timezone
    now = datetime.utcnow().isoformat() + "Z"
    
    return {
        "amount": round(amount, 2),  # Round to cents
        "borrower": borrower,
        "status": "",  # No status until trading service captures it
        "interest_rate": interest_rate,
        "term_months": term_months,
        "created_at": now,
        "updated_at": now
    }


async def create_and_publish_deal(deal_data: dict) -> str:
    """Persist a deal to MongoDB and publish ADD event to Redis.
    
    This function encapsulates the common pattern of:
        1. Inserting a deal into MongoDB
        2. Publishing an ADD event to the Redis stream
    
    Args:
        deal_data: Deal dictionary with all required fields (amount, borrower, etc.)
    
    Returns:
        str: The MongoDB ObjectId of the created deal
    
    Raises:
        Exception: If MongoDB or Redis operations fail
    
    Event Flow:
        Deal → MongoDB → Redis Stream → Trading Service (generates trades)
                                      → GraphQL Subscriptions (notify clients)
    
    Note:
        This function uses the global MongoDBClient and RedisClient instances.
        The deal_data dict will be modified to include the generated _id field.
    """
    # Step 1: Persist to MongoDB
    deal_id = await MongoDBClient.insert_one("deals", deal_data)
    deal_data["_id"] = deal_id  # Add generated ID to data for event
    
    # Step 2: Publish ADD event to Redis stream
    # This triggers downstream processing (trading service creates trades)
    await RedisClient.publish("deals:stream", {
        "event_type": "ADD",
        "deal": json.dumps(deal_data)  # Serialize deal as JSON string
    })
    
    return deal_id


class OriginationService:
    """Background service that automatically generates random deals.
    
    This service runs a continuous loop that:
        1. Generates a random deal (amount, borrower, terms)
        2. Inserts the deal into MongoDB
        3. Publishes an ADD event to Redis stream
        4. Waits for the configured interval
        5. Repeats indefinitely until stopped
    
    The generated deals trigger downstream processing:
        - Trading service consumes ADD events and creates trades
        - GraphQL subscriptions notify clients of new deals
        - Gateway receives federated queries including the new deals
    
    Configuration:
        _interval: Time between deal generations (default: 5 seconds)
                  Can be customized by calling start(interval=N)
    
    Class Attributes:
        _task: The asyncio.Task running the generation loop
        _running: Boolean flag controlling the loop
        _interval: Seconds between deal generations
        BORROWER_NAMES: Pool of company names for random selection
    
    Lifecycle:
        1. Service factory calls start() during app startup
        2. Origination loop begins generating deals
        3. Continues until stop() is called during shutdown
    
    Example Generated Deal:
        {
            "amount": 125750.50,
            "borrower": "Innovation Labs",
            "status": "pending",
            "interest_rate": 6.75,
            "term_months": 48,
            "created_at": "2025-11-28T10:30:45Z",
            "updated_at": "2025-11-28T10:30:45Z"
        }
    """
    
    # Class-level state (singleton pattern)
    _task: Optional[asyncio.Task] = None
    _running: bool = False
    _interval: float = 5.0  # Default: generate a deal every 5 seconds
    
    # Sample company names for realistic demo data
    # In production, these would come from actual loan applications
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
        """Start the deal origination service.
        
        Begins the background loop that generates deals at regular intervals.
        Idempotent - safe to call multiple times.
        
        Args:
            interval: Optional custom interval in seconds between deal generations
                     If not provided, uses default (5.0 seconds)
        
        Example:
            # Start with default interval (5 seconds)
            await OriginationService.start()
            
            # Start with custom interval (10 seconds)
            await OriginationService.start(interval=10.0)
        
        Note:
            Called automatically by the service factory during app startup.
        """
        # Idempotency check - don't start if already running
        if cls._running:
            return
        
        # Apply custom interval if provided
        if interval:
            cls._interval = interval
        
        # Start the service
        cls._running = True
        cls._task = asyncio.create_task(cls._origination_loop())
    
    @classmethod
    async def stop(cls) -> None:
        """Stop the deal origination service.
        
        Gracefully shuts down the origination loop by cancelling the task
        and waiting for it to complete. Idempotent - safe to call multiple times.
        
        Note:
            Called automatically by the service factory during app shutdown.
        """
        cls._running = False
        if cls._task:
            cls._task.cancel()
            try:
                await cls._task
            except asyncio.CancelledError:
                # Expected during cancellation
                pass
    
    @classmethod
    def _generate_random_deal(cls) -> dict:
        """Generate random deal data for demonstration.
        
        Deprecated: This method now delegates to generate_random_deal_data().
        Kept for backward compatibility.
        
        Returns:
            Dictionary with all required deal fields
        """
        return generate_random_deal_data()
    
    @classmethod
    async def _origination_loop(cls) -> None:
        """Main origination loop - runs indefinitely generating deals.
        
        This is the core implementation that:
            1. Generates a random deal
            2. Saves it to MongoDB (persistence)
            3. Publishes an event to Redis (cross-service communication)
            4. Waits for the interval
            5. Repeats until stopped
        
        Error Handling:
            - CancelledError: Breaks the loop cleanly (expected during shutdown)
            - Other exceptions: Logged but don't stop the service (resilience)
        
        Event Flow:
            Deal → MongoDB → Redis Stream → Trading Service (generates trades)
                                          → GraphQL Subscriptions (notify clients)
        
        Design Decision - Continue on Error:
            We catch and log exceptions but keep the service running. This prevents
            temporary issues (database hiccup, network blip) from killing the entire
            service. The origination loop is resilient and self-healing.
        
        Note:
            Private method (_prefix) - only called internally by start().
        """
        while cls._running:
            try:
                # Step 1: Generate random deal data
                deal_data = generate_random_deal_data()
                
                # Step 2: Persist to MongoDB and publish to Redis
                deal_id = await create_and_publish_deal(deal_data)
                
                # Log for observability (visible in service logs)
                print(f"Generated new deal: {deal_id} - {deal_data['borrower']} - ${deal_data['amount']:,.2f}")
                
                # Step 3: Wait before generating next deal
                await asyncio.sleep(cls._interval)
                
            except asyncio.CancelledError:
                # Service is shutting down - exit loop cleanly
                break
                
            except Exception as e:
                # Transient error (DB unavailable, Redis error, etc.)
                # Log the error but keep the service running
                print(f"Origination error: {e}")
                
                # Wait before retrying to avoid tight error loop
                await asyncio.sleep(cls._interval)
    
    @classmethod
    def is_running(cls) -> bool:
        """Check if the origination service is currently running.
        
        Returns:
            bool: True if deals are being generated, False otherwise
        
        Note:
            Used by health check endpoint to report origination status.
        """
        return cls._running

