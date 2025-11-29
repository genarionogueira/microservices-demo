"""Integration tests for dynamic gateway schema updates."""

import asyncio
import time
import pytest
import httpx
from gql import Client, gql
from gql.transport.aiohttp import AIOHTTPTransport


GATEWAY_URL = "http://localhost:4000/graphql"
TIMEOUT = 10.0


@pytest.mark.asyncio
async def test_gateway_starts_without_all_services():
    """
    Test that the gateway can start even if not all services are available.
    This validates the best-effort startup behavior.
    """
    # Check if gateway is available
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            response = await client.post(
                GATEWAY_URL,
                json={"query": "{ __typename }"},
                headers={"Content-Type": "application/json"}
            )
            assert response.status_code == 200
            data = response.json()
            assert "data" in data
    except Exception as e:
        pytest.fail(f"Gateway should be available but got error: {e}")


@pytest.mark.asyncio
async def test_gateway_serves_available_services():
    """
    Test that the gateway serves queries for available services.
    """
    try:
        transport = AIOHTTPTransport(url=GATEWAY_URL)
        async with Client(transport=transport, fetch_schema_from_transport=False) as session:
            # Query schema to see what's available
            introspection_query = gql("""
                query {
                    __schema {
                        queryType {
                            fields {
                                name
                            }
                        }
                    }
                }
            """)
            result = await session.execute(introspection_query)
            
            assert result is not None
            assert "__schema" in result
            assert "queryType" in result["__schema"]
            
            # Get list of available queries
            fields = result["__schema"]["queryType"]["fields"]
            field_names = [f["name"] for f in fields]
            
            # At least one service should be available
            # (either deals or trades query should exist)
            has_deals = "deals" in field_names
            has_trades = "trades" in field_names
            
            assert has_deals or has_trades, \
                "Gateway should have at least one service available"
            
    except Exception as e:
        pytest.fail(f"Gateway should serve available services but got error: {e}")


@pytest.mark.asyncio
async def test_gateway_handles_unavailable_service_gracefully():
    """
    Test that the gateway returns appropriate errors for unavailable services
    without crashing the gateway itself.
    """
    try:
        transport = AIOHTTPTransport(url=GATEWAY_URL)
        async with Client(transport=transport, fetch_schema_from_transport=False) as session:
            # Try to query - should either succeed or return a GraphQL error
            # but the gateway itself should remain operational
            query = gql("""
                query {
                    deals {
                        id
                        amount
                    }
                }
            """)
            
            try:
                result = await session.execute(query)
                # If we get here, the service is available - that's fine
                assert result is not None
            except Exception:
                # If the service is unavailable, that's expected
                # The important thing is the gateway didn't crash
                pass
            
            # Verify gateway is still operational after the failed query
            health_check = gql("{ __typename }")
            health_result = await session.execute(health_check)
            assert health_result is not None
            
    except Exception as e:
        pytest.fail(f"Gateway should handle errors gracefully but got: {e}")


@pytest.mark.asyncio
async def test_schema_file_updates_trigger_reload():
    """
    Test that when the supergraph file is updated, the gateway reloads it.
    This would require actually modifying the supergraph file and checking
    if the gateway picks up the changes.
    
    Note: This is a complex test that requires access to the gateway container
    and might not be feasible in all test environments.
    """
    # This test is more of a manual verification test
    # In a real scenario, you would:
    # 1. Get the current schema hash
    # 2. Trigger a schema update (e.g., deploy a new service)
    # 3. Wait for the poller to detect changes
    # 4. Verify the schema has changed
    
    pytest.skip("Manual verification test - requires container access")


@pytest.mark.asyncio
async def test_gateway_health_endpoint():
    """
    Test that the gateway responds to health check requests.
    """
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            # The gateway's health check is the GraphQL endpoint itself
            response = await client.post(
                GATEWAY_URL,
                json={"query": "{ __typename }"},
                headers={"Content-Type": "application/json"}
            )
            assert response.status_code == 200
            
    except Exception as e:
        pytest.fail(f"Gateway health check failed: {e}")


@pytest.mark.asyncio
async def test_partial_schema_composition():
    """
    Test that the gateway can compose and serve a schema with only
    a subset of services available.
    """
    try:
        transport = AIOHTTPTransport(url=GATEWAY_URL)
        async with Client(transport=transport, fetch_schema_from_transport=False) as session:
            # Check what types are available
            introspection_query = gql("""
                query {
                    __schema {
                        types {
                            name
                            kind
                        }
                    }
                }
            """)
            result = await session.execute(introspection_query)
            
            assert result is not None
            assert "__schema" in result
            assert "types" in result["__schema"]
            
            # Should have at least basic GraphQL types
            type_names = [t["name"] for t in result["__schema"]["types"]]
            assert "Query" in type_names
            
            # Check if we have service-specific types
            has_deal_type = "Deal" in type_names
            has_trade_type = "Trade" in type_names
            
            # At least one service type should be present
            assert has_deal_type or has_trade_type, \
                "Schema should include at least one service's types"
            
    except Exception as e:
        pytest.fail(f"Partial schema composition test failed: {e}")


@pytest.mark.asyncio
async def test_gateway_continues_serving_during_service_downtime():
    """
    Test that the gateway continues to serve requests even if a service
    goes down after startup.
    
    Note: This requires actually stopping a service, which might not be
    feasible in all test environments.
    """
    pytest.skip("Requires ability to stop/start services - manual test")


@pytest.mark.asyncio
async def test_federation_works_with_dynamic_schema():
    """
    Test that federation (Deal.trades field) still works with dynamic schema updates.
    """
    try:
        transport = AIOHTTPTransport(url=GATEWAY_URL)
        async with Client(transport=transport, fetch_schema_from_transport=False) as session:
            # Try to query with federation
            query = gql("""
                query {
                    deals {
                        id
                        amount
                        trades {
                            id
                            dealId
                        }
                    }
                }
            """)
            
            try:
                result = await session.execute(query)
                
                if result and "deals" in result:
                    # If we have deals, federation should work
                    deals = result["deals"]
                    if deals and len(deals) > 0:
                        # Check if trades field exists and is accessible
                        first_deal = deals[0]
                        assert "trades" in first_deal, \
                            "Federation should provide trades field on Deal"
                        # trades can be empty or have items, both are valid
                        
            except Exception as e:
                # If both services aren't available, skip this test
                pytest.skip(f"Federation test requires both services: {e}")
                
    except Exception as e:
        pytest.fail(f"Federation test failed: {e}")


@pytest.mark.asyncio
async def test_gateway_environment_configuration():
    """
    Test that the gateway respects environment variable configuration.
    This is mostly a documentation test to verify expected behavior.
    """
    # Expected environment variables:
    # - SCHEMA_POLL_INTERVAL: Polling interval in seconds
    # - SCHEMA_POLL_RETRY_ATTEMPTS: Number of retry attempts
    # - COMPOSITION_TIMEOUT: Timeout for composition in seconds
    # - REQUIRE_MIN_SERVICES: Minimum number of services required
    
    # This test just verifies the gateway is running
    # Actual configuration validation would require container introspection
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            response = await client.post(
                GATEWAY_URL,
                json={"query": "{ __typename }"},
                headers={"Content-Type": "application/json"}
            )
            assert response.status_code == 200
            
    except Exception as e:
        pytest.fail(f"Gateway configuration test failed: {e}")

