#!/usr/bin/env python3
"""
Test script for Deals Origination Service with Redis and MongoDB.
Run with: poetry run python scripts/test_all.py
"""

import asyncio
import sys
from colorama import init, Fore, Style
import httpx
from gql import Client, gql
from gql.transport.aiohttp import AIOHTTPTransport
from gql.transport.websockets import WebsocketsTransport

# Initialize colorama for cross-platform colored output
init(autoreset=True)

# Configuration
BASE_URL = "http://localhost:8000"
GRAPHQL_URL = f"{BASE_URL}/graphql"
HEALTH_URL = f"{BASE_URL}/health"
TIMEOUT = 10.0

# Test counters
passed = 0
failed = 0
skipped = 0
test_number = 0


def print_header(text: str) -> None:
    """Print a formatted header."""
    print(f"\n{Fore.BLUE}{'=' * 40}{Style.RESET_ALL}")
    print(f"{Fore.BLUE}{text}{Style.RESET_ALL}")
    print(f"{Fore.BLUE}{'=' * 40}{Style.RESET_ALL}\n")


def print_step(text: str) -> None:
    """Print a test step."""
    global test_number
    test_number += 1
    print(f"\n{Fore.CYAN}[Step {test_number}]{Style.RESET_ALL} {Fore.YELLOW}{text}{Style.RESET_ALL}")


def print_test(text: str) -> None:
    """Print a test description."""
    print(f"{Fore.YELLOW}→ Testing: {text}{Style.RESET_ALL}")


def print_progress(text: str) -> None:
    """Print progress information."""
    print(f"{Fore.CYAN}  → {text}{Style.RESET_ALL}")


def print_success(text: str) -> None:
    """Print a success message."""
    global passed
    print(f"{Fore.GREEN}✓ PASS: {text}{Style.RESET_ALL}")
    passed += 1


def print_error(text: str) -> None:
    """Print an error message."""
    global failed
    print(f"{Fore.RED}✗ FAIL: {text}{Style.RESET_ALL}")
    failed += 1


def print_skip(text: str) -> None:
    """Print a skip message."""
    global skipped
    print(f"{Fore.YELLOW}⊘ SKIP: {text}{Style.RESET_ALL}")
    skipped += 1


async def check_service() -> bool:
    """Check if the service is available."""
    print_header("Checking Service Availability")
    print_step("Checking if service is running...")
    
    print_progress(f"Connecting to {HEALTH_URL} (timeout: {TIMEOUT}s)")
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            response = await client.get(HEALTH_URL)
            if response.status_code == 200:
                print_success(f"Service is available at {BASE_URL}")
                return True
            else:
                print_error(f"Service returned status code {response.status_code}")
                return False
    except Exception as e:
        print_error(f"Service is not available at {BASE_URL}: {e}")
        print(f"{Fore.YELLOW}Make sure the service is running with: docker-compose up{Style.RESET_ALL}")
        return False


async def test_health() -> None:
    """Test the health check endpoint."""
    print_header("Testing Health Check Endpoint")
    print_step(f"Testing GET {HEALTH_URL}")
    
    print_progress("Sending request...")
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            response = await client.get(HEALTH_URL)
            print_progress("Parsing response...")
            
            if response.status_code == 200:
                data = response.json()
                required_fields = ["status", "redis", "mongodb", "origination"]
                missing_fields = [field for field in required_fields if field not in data]
                
                if not missing_fields:
                    print_success("Health check endpoint")
                    print(f"Response: {data}")
                    
                    # Check origination service status
                    if data.get("origination") == "running":
                        print_success("Origination service is running")
                    else:
                        print_error("Origination service is not running")
                else:
                    print_error(f"Health check endpoint - missing fields: {missing_fields}")
                    print(f"Response: {response.text}")
            else:
                print_error(f"Health check endpoint (status code: {response.status_code})")
                print(f"Response: {response.text}")
    except Exception as e:
        print_error(f"Health check endpoint: {e}")


async def test_graphql_query(query_name: str, query: str, description: str) -> None:
    """Test a GraphQL query."""
    print_test(description)
    print_progress(f"Sending GraphQL query to {GRAPHQL_URL}...")
    
    try:
        transport = AIOHTTPTransport(url=GRAPHQL_URL)
        async with Client(transport=transport, fetch_schema_from_transport=False) as session:
            result = await session.execute(gql(query))
            print_progress("Parsing response...")
            
            # gql library returns data directly, not wrapped in {"data": ...}
            # Check if result is a dict (successful response) and not an error
            if isinstance(result, dict) and result and "errors" not in result:
                print_success(query_name)
                print(f"Response: {result}")
            elif isinstance(result, dict) and "errors" in result:
                print_error(f"{query_name} - GraphQL errors")
                print(f"Errors: {result.get('errors', [])}")
            elif result is None:
                print_error(f"{query_name} - No data returned")
            else:
                # Result is valid data (could be a dict with the query result)
                print_success(query_name)
                print(f"Response: {result}")
    except Exception as e:
        print_error(f"{query_name}: {e}")
        import traceback
        print(f"{Fore.YELLOW}Error details:{Style.RESET_ALL}")
        traceback.print_exc()


async def test_graphql_mutation(mutation_name: str, mutation: str, description: str) -> None:
    """Test a GraphQL mutation."""
    print_test(description)
    print_progress(f"Sending GraphQL mutation to {GRAPHQL_URL}...")
    
    try:
        transport = AIOHTTPTransport(url=GRAPHQL_URL)
        async with Client(transport=transport, fetch_schema_from_transport=False) as session:
            result = await session.execute(gql(mutation))
            print_progress("Parsing response...")
            
            # gql library returns data directly, not wrapped in {"data": ...}
            # Check if result is a dict (successful response) and not an error
            if isinstance(result, dict) and result and "errors" not in result:
                print_success(mutation_name)
                print(f"Response: {result}")
                return result
            elif isinstance(result, dict) and "errors" in result:
                print_error(f"{mutation_name} - GraphQL errors")
                print(f"Errors: {result.get('errors', [])}")
                return None
            elif result is None:
                print_error(f"{mutation_name} - No data returned")
                return None
            else:
                # Result is valid data (could be a dict with the mutation result)
                print_success(mutation_name)
                print(f"Response: {result}")
                return result
    except Exception as e:
        print_error(f"{mutation_name}: {e}")
        import traceback
        print(f"{Fore.YELLOW}Error details:{Style.RESET_ALL}")
        traceback.print_exc()
        return None


async def test_subscription() -> None:
    """Test GraphQL subscription for deal updates."""
    print_header("Testing GraphQL Subscription")
    print_step("Testing dealUpdates subscription")
    
    print_test("Subscribing to deal updates stream (will wait up to 10 seconds for messages)")
    print_progress("Converting HTTP URL to WebSocket URL...")
    
    # Convert HTTP URL to WebSocket URL
    # Strawberry GraphQL with FastAPI uses the same /graphql endpoint for WebSockets
    ws_url = GRAPHQL_URL.replace("http://", "ws://").replace("https://", "wss://")
    print_progress(f"WebSocket URL: {ws_url}")
    
    subscription_query = """
    subscription {
        dealUpdates {
            eventType
            deal {
                id
                amount
                borrower
                status
                interestRate
                termMonths
                createdAt
                updatedAt
            }
        }
    }
    """
    
    print_progress("Sending subscription request...")
    print_progress("Waiting for deal update messages (timeout: 10 seconds)...")
    print_progress("Note: Origination service generates deals every 5 seconds, so you should receive messages")
    
    try:
        transport = WebsocketsTransport(url=ws_url)
        async with Client(transport=transport, fetch_schema_from_transport=False) as session:
            message_count = 0
            event_types = set()
            
            async def collect_messages():
                """Collect messages from subscription with timeout."""
                nonlocal message_count, event_types
                try:
                    async for result in session.subscribe(gql(subscription_query)):
                        # gql library returns data directly, check for dealUpdates field
                        if result is not None:
                            # Debug: print what we received
                            print_progress(f"Received raw result: {type(result)} - {result}")
                            
                            if isinstance(result, dict):
                                # Check if we have dealUpdates data
                                if "dealUpdates" in result:
                                    deal_update = result["dealUpdates"]
                                    message_count += 1
                                    event_type = deal_update.get("eventType", "UNKNOWN")
                                    event_types.add(event_type)
                                    
                                    print_progress(f"Received message #{message_count} - Event: {event_type}")
                                    print_success(f"Received deal update: {event_type}")
                                    print(f"Message: {deal_update}")
                                    
                                    if message_count >= 3:
                                        break
                                elif result:  # Any non-empty dict is valid
                                    message_count += 1
                                    print_progress(f"Received message #{message_count}")
                                    print_success("Received deal update message")
                                    print(f"Message: {result}")
                                    
                                    if message_count >= 3:
                                        break
                except asyncio.CancelledError:
                    pass
                except Exception as e:
                    print_progress(f"Error in subscription loop: {e}")
                    raise
            
            # Run subscription with 10 second timeout (origination generates every 5 seconds)
            try:
                await asyncio.wait_for(collect_messages(), timeout=10.0)
            except asyncio.TimeoutError:
                print_progress("Timeout reached (10 seconds)")
            except Exception as e:
                print_progress(f"Subscription error: {e}")
            
            if message_count > 0:
                print_success(f"Subscription test (received {message_count} message(s))")
                if event_types:
                    print_progress(f"Event types received: {', '.join(event_types)}")
            else:
                print_error("Subscription test (no messages received within timeout)")
                print(f"{Fore.YELLOW}Note: Make sure the origination service is running and generating deals{Style.RESET_ALL}")
                print(f"{Fore.YELLOW}Deals are generated every 5 seconds, so you should receive messages quickly{Style.RESET_ALL}")
                print(f"{Fore.YELLOW}WebSocket URL used: {ws_url}{Style.RESET_ALL}")
    except ImportError:
        print_skip("Subscription test (websockets transport not available)")
        print(f"{Fore.YELLOW}Install gql with websockets support: poetry add gql[all]{Style.RESET_ALL}")
    except Exception as e:
        print_error(f"Subscription test: {e}")
        import traceback
        print(f"{Fore.YELLOW}Error details:{Style.RESET_ALL}")
        traceback.print_exc()
        print(f"{Fore.YELLOW}You can test subscriptions manually at {BASE_URL}/graphql{Style.RESET_ALL}")


async def main() -> None:
    """Main test execution."""
    print_header("Deals Origination Service Test Suite")
    print(f"Base URL: {BASE_URL}")
    print(f"GraphQL URL: {GRAPHQL_URL}")
    print(f"Health URL: {HEALTH_URL}")
    print(f"Timeout: {TIMEOUT}s")
    print()
    
    # Check service availability
    print_step("Service availability check")
    if not await check_service():
        sys.exit(1)
    
    # Test health endpoint
    print_step("Health endpoint test")
    await test_health()
    
    # Test GraphQL queries
    print_header("Testing GraphQL Queries")
    
    print_step("Deals query test")
    await test_graphql_query(
        "deals",
        """
        query {
            deals {
                id
                amount
                borrower
                status
                interestRate
                termMonths
                createdAt
                updatedAt
            }
        }
        """,
        "Query all deals"
    )
    
    # Test GraphQL mutations
    print_header("Testing GraphQL Mutations")
    
    print_step("Add deal mutation test")
    add_result = await test_graphql_mutation(
        "addDeal",
        """
        mutation {
            addDeal(
                amount: 250000.0
                borrower: "Test Company Inc"
                interestRate: 6.5
                termMonths: 36
            ) {
                id
                amount
                borrower
                status
                interestRate
                termMonths
            }
        }
        """,
        "Add a new deal"
    )
    
    # Extract deal ID for deletion test
    deal_id = None
    if add_result and "addDeal" in add_result:
        deal_id = add_result["addDeal"].get("id")
        if deal_id:
            print_progress(f"Created deal with ID: {deal_id}")
    
    # Test reading deals after adding one
    print_step("Deals query after adding test")
    await test_graphql_query(
        "dealsAfterAdd",
        """
        query {
            deals {
                id
                amount
                borrower
                status
            }
        }
        """,
        "Query deals after adding one"
    )
    
    # Test delete mutation if we have a deal ID
    if deal_id:
        print_step("Delete deal mutation test")
        await test_graphql_mutation(
            "deleteDeal",
            f"""
            mutation {{
                deleteDeal(id: "{deal_id}")
            }}
            """,
            f"Delete deal with ID: {deal_id}"
        )
        
        # Test reading deals after deletion
        print_step("Deals query after deletion test")
        await test_graphql_query(
            "dealsAfterDelete",
            """
            query {
                deals {
                    id
                    amount
                    borrower
                }
            }
            """,
            "Query deals after deleting one"
        )
    else:
        print_skip("Delete deal mutation test (no deal ID available)")
    
    # Test subscription
    print_step("GraphQL subscription test")
    await test_subscription()
    
    # Print summary
    print_header("Test Summary")
    print(f"{Fore.GREEN}Passed: {passed}{Style.RESET_ALL}")
    if skipped > 0:
        print(f"{Fore.YELLOW}Skipped: {skipped}{Style.RESET_ALL}")
    if failed > 0:
        print(f"{Fore.RED}Failed: {failed}{Style.RESET_ALL}")
    print(f"{Fore.CYAN}Total tests: {passed + failed + skipped}{Style.RESET_ALL}")
    
    if failed == 0:
        print(f"\n{Fore.GREEN}All tests passed!{Style.RESET_ALL}")
        if skipped > 0:
            print(f"{Fore.YELLOW}({skipped} test(s) were skipped){Style.RESET_ALL}")
        sys.exit(0)
    else:
        print(f"\n{Fore.RED}Some tests failed.{Style.RESET_ALL}")
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
