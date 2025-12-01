#!/usr/bin/env python3
"""Quick test to verify concurrent deal processing."""

import asyncio
import time
from gql import Client, gql
from gql.transport.aiohttp import AIOHTTPTransport

GRAPHQL_URL = "http://localhost:4000/graphql"

async def create_deals(count: int):
    """Create deals."""
    transport = AIOHTTPTransport(url=GRAPHQL_URL)
    async with Client(transport=transport, fetch_schema_from_transport=False) as session:
        mutation = gql("""
            mutation CreateDeals($count: Int!) {
                createDeals(count: $count) {
                    id
                    amount
                }
            }
        """)
        result = await session.execute(mutation, variable_values={"count": count})
        return result.get("createDeals", [])

async def main():
    print("Creating 5 deals to test concurrent processing...")
    print("Watch the Docker logs: docker logs -f trading-svc")
    print()
    
    start = time.time()
    deals = await create_deals(5)
    elapsed = time.time() - start
    
    print(f"✓ Created {len(deals)} deals in {elapsed:.1f}s")
    print()
    print("Check the trading service logs for 'Spawned concurrent task' messages")
    print("Run: docker logs trading-svc --tail 50")

if __name__ == "__main__":
    asyncio.run(main())

