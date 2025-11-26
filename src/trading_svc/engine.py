"""Trading engine and background service for filling deals with trades."""

import asyncio
import json
import random
from datetime import datetime
from typing import Any, Dict, List, Optional

try:
    # Local development, when src is on PYTHONPATH
    from service.datasources import MongoDBClient, RedisClient
except ImportError:  # pragma: no cover - runtime fallback for Docker
    from src.service.datasources import MongoDBClient, RedisClient


def generate_trades_for_deal(
    deal: Dict[str, Any],
    rng: Optional[random.Random] = None,
) -> List[Dict[str, Any]]:
    """Generate one or more trades that (approximately) fill a deal amount.

    This function is pure and side-effect free: it only returns trade dicts.
    """
    rng = rng or random.Random()

    deal_id = str(deal.get("_id") or deal.get("id") or "")
    total_amount = float(deal.get("amount", 0.0))
    if total_amount <= 0:
        return []

    # Choose a random number of trades between 1 and 5
    num_trades = rng.randint(1, 5)

    # Generate random weights and normalize them to sum to 1.0
    weights = [rng.random() for _ in range(num_trades)]
    weight_sum = sum(weights)
    normalized = [w / weight_sum for w in weights]

    # Allocate amounts with two decimal precision and fix rounding on the last trade
    raw_amounts = [round(total_amount * w, 2) for w in normalized]
    diff = round(total_amount - sum(raw_amounts), 2)
    raw_amounts[-1] = round(raw_amounts[-1] + diff, 2)

    now = datetime.utcnow().isoformat() + "Z"
    sides = ["buy", "sell"]

    trades: List[Dict[str, Any]] = []
    for amt in raw_amounts:
        if amt <= 0:
            continue

        trade: Dict[str, Any] = {
            "deal_id": deal_id,
            "amount": amt,
            # Simulate a price between 90 and 110 as a simple test harness
            "price": round(rng.uniform(90.0, 110.0), 2),
            "side": rng.choice(sides),
            "status": "filled",
            "created_at": now,
            "updated_at": now,
        }
        trades.append(trade)

    return trades


class TradingService:
    """Background service that subscribes to deals stream and creates trades."""

    _task: Optional[asyncio.Task] = None
    _running: bool = False
    _stream_name: str = "deals:stream"

    @classmethod
    async def start(cls) -> None:
        """Start the trading service."""
        if cls._running:
            return
        cls._running = True
        cls._task = asyncio.create_task(cls._trading_loop())

    @classmethod
    async def stop(cls) -> None:
        """Stop the trading service."""
        cls._running = False
        if cls._task:
            cls._task.cancel()
            try:
                await cls._task
            except asyncio.CancelledError:
                pass

    @classmethod
    def is_running(cls) -> bool:
        """Check if the trading service is running."""
        return cls._running

    @classmethod
    async def _trading_loop(cls) -> None:
        """Main loop consuming deal events from Redis and creating trades."""
        start_id = "$"
        while cls._running:
            try:
                async for _message_id, message_data in RedisClient.subscribe_stream(
                    stream_name=cls._stream_name,
                    start_id=start_id,
                    block_ms=1000,
                    count=10,
                ):
                    await cls.handle_stream_message(message_data)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                print(f"TradingService error: {exc}")
                await asyncio.sleep(1.0)

    @classmethod
    async def handle_stream_message(cls, message_data: Dict[str, Any]) -> None:
        """Process a single message from the deals stream."""
        event_type = message_data.get("event_type", "")
        if event_type != "ADD":
            return

        deal_json = message_data.get("deal", "{}")
        try:
            deal_data = json.loads(deal_json)
        except json.JSONDecodeError:
            print("TradingService received invalid deal JSON; skipping")
            return

        trades = generate_trades_for_deal(deal_data)
        for trade in trades:
            await MongoDBClient.insert_one("trades", trade)


