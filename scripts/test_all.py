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
# Gateway configuration (unified GraphQL endpoint)
GATEWAY_URL = "http://localhost:4000"
GRAPHQL_URL = f"{GATEWAY_URL}/graphql"

# Individual service URLs (for health checks only)
DEALS_BASE_URL = "http://localhost:8000"
DEALS_HEALTH_URL = f"{DEALS_BASE_URL}/health"

TRADING_BASE_URL = "http://localhost:8001"
TRADING_HEALTH_URL = f"{TRADING_BASE_URL}/health"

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


async def check_gateway() -> bool:
    """Check if the gateway is available."""
    print_header("Checking Gateway Availability")
    print_step("Checking if GraphQL gateway is running...")
    
    print_progress(f"Connecting to {GRAPHQL_URL} (timeout: {TIMEOUT}s)")
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            # Test with a simple introspection query
            response = await client.post(
                GRAPHQL_URL,
                json={"query": "{ __typename }"},
                headers={"Content-Type": "application/json"}
            )
            if response.status_code == 200:
                data = response.json()
                if "data" in data and "__typename" in data["data"]:
                    print_success(f"Gateway is available at {GATEWAY_URL}")
                    return True
                else:
                    print_error(f"Gateway returned unexpected response: {data}")
                    return False
            else:
                print_error(f"Gateway returned status code {response.status_code}")
                return False
    except Exception as e:
        print_error(f"Gateway is not available at {GATEWAY_URL}: {e}")
        print(f"{Fore.YELLOW}Make sure the gateway is running with: docker-compose up gateway{Style.RESET_ALL}")
        return False


async def check_deals_service() -> bool:
    """Check if the deals service is available."""
    print_header("Checking Deals Service Availability")
    print_step("Checking if deals service is running...")
    
    print_progress(f"Connecting to {DEALS_HEALTH_URL} (timeout: {TIMEOUT}s)")
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            response = await client.get(DEALS_HEALTH_URL)
            if response.status_code == 200:
                print_success(f"Deals service is available at {DEALS_BASE_URL}")
                return True
            else:
                print_error(f"Deals service returned status code {response.status_code}")
                return False
    except Exception as e:
        print_error(f"Deals service is not available at {DEALS_BASE_URL}: {e}")
        print(f"{Fore.YELLOW}Make sure the service is running with: docker-compose up deals-svc{Style.RESET_ALL}")
        return False


async def check_trading_service() -> bool:
    """Check if the trading service is available."""
    print_header("Checking Trading Service Availability")
    print_step("Checking if trading service is running...")
    
    print_progress(f"Connecting to {TRADING_HEALTH_URL} (timeout: {TIMEOUT}s)")
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            response = await client.get(TRADING_HEALTH_URL)
            if response.status_code == 200:
                print_success(f"Trading service is available at {TRADING_BASE_URL}")
                return True
            else:
                print_error(f"Trading service returned status code {response.status_code}")
                return False
    except Exception as e:
        print_error(f"Trading service is not available at {TRADING_BASE_URL}: {e}")
        print(f"{Fore.YELLOW}Make sure the trading service is running with: docker-compose up trading-svc{Style.RESET_ALL}")
        return False


async def test_deals_health() -> None:
    """Test the deals service health check endpoint."""
    print_header("Testing Deals Service Health Check Endpoint")
    print_step(f"Testing GET {DEALS_HEALTH_URL}")
    
    print_progress("Sending request...")
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            response = await client.get(DEALS_HEALTH_URL)
            print_progress("Parsing response...")
            
            if response.status_code == 200:
                data = response.json()
                required_fields = ["status", "redis", "mongodb", "origination"]
                missing_fields = [field for field in required_fields if field not in data]
                
                if not missing_fields:
                    print_success("Deals service health check endpoint")
                    print(f"Response: {data}")
                    
                    # Check origination service status
                    if data.get("origination") == "running":
                        print_success("Origination service is running")
                    else:
                        print_error("Origination service is not running")
                else:
                    print_error(f"Deals health check endpoint - missing fields: {missing_fields}")
                    print(f"Response: {response.text}")
            else:
                print_error(f"Deals health check endpoint (status code: {response.status_code})")
                print(f"Response: {response.text}")
    except Exception as e:
        print_error(f"Deals health check endpoint: {e}")


async def test_trading_health() -> None:
    """Test the health check endpoint of the trading service."""
    print_header("Testing Trading Service Health Check Endpoint")
    print_step(f"Testing GET {TRADING_HEALTH_URL}")
    
    print_progress("Sending request to trading service...")
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            response = await client.get(TRADING_HEALTH_URL)
            print_progress("Parsing response...")
            
            if response.status_code == 200:
                data = response.json()
                required_fields = ["status", "redis", "mongodb", "trading"]
                missing_fields = [field for field in required_fields if field not in data]
                
                if not missing_fields:
                    print_success("Trading service health check endpoint")
                    print(f"Response: {data}")
                    
                    if data.get("trading") == "running":
                        print_success("Trading background service is running")
                    else:
                        print_error("Trading background service is not running")
                else:
                    print_error(f"Trading health check endpoint - missing fields: {missing_fields}")
                    print(f"Response: {response.text}")
            else:
                print_error(f"Trading health check endpoint (status code: {response.status_code})")
                print(f"Response: {response.text}")
    except Exception as e:
        print_error(f"Trading health check endpoint: {e}")
        import traceback
        print(f"{Fore.YELLOW}Error details:{Style.RESET_ALL}")
        traceback.print_exc()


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
    """
    End-to-end check that deals-svc is continuously generating deals and
    pushing them to clients via GraphQL subscriptions through the gateway.

    This exercises:
    - OriginationService producing deals and publishing to Redis \"deals:stream\"
    - The dealUpdates subscription consuming that stream and sending events
      over WebSockets to external clients via the gateway.
    """
    print_header("Testing GraphQL Subscription via Gateway")
    print_step("Testing dealUpdates subscription via gateway")
    
    print_test("Subscribing to deal updates stream via gateway (will wait up to 10 seconds for messages)")
    print_progress("Converting HTTP URL to WebSocket URL...")
    
    # Convert HTTP URL to WebSocket URL
    # GraphQL Mesh gateway uses the same /graphql endpoint for WebSockets
    ws_url = GRAPHQL_URL.replace("http://", "ws://").replace("https://", "wss://")
    print_progress(f"WebSocket URL (Gateway): {ws_url}")
    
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
                print_success(f"Subscription test via gateway (received {message_count} message(s))")
                if event_types:
                    print_progress(f"Event types received: {', '.join(event_types)}")
            else:
                print_error("Subscription test via gateway (no messages received within timeout)")
                print(f"{Fore.YELLOW}Note: Make sure the origination service is running and generating deals{Style.RESET_ALL}")
                print(f"{Fore.YELLOW}Deals are generated every 5 seconds, so you should receive messages quickly{Style.RESET_ALL}")
                print(f"{Fore.YELLOW}WebSocket URL used: {ws_url}{Style.RESET_ALL}")
    except ImportError:
        print_skip("Subscription test (websockets transport not available)")
        print(f"{Fore.YELLOW}Install gql with websockets support: poetry add gql[all]{Style.RESET_ALL}")
    except Exception as e:
        print_error(f"Subscription test via gateway: {e}")
        import traceback
        print(f"{Fore.YELLOW}Error details:{Style.RESET_ALL}")
        traceback.print_exc()
        print(f"{Fore.YELLOW}You can test subscriptions manually at {GATEWAY_URL}/graphql{Style.RESET_ALL}")


async def test_deal_with_trades_federation(deal_id: str) -> None:
    """
    Test that federation is working by querying a specific deal with its trades field.
    This validates that the Deal.trades field extension from trading-svc is accessible
    through the gateway.
    """
    print_header("Testing Federation: Deal with Trades Field")
    print_step(f"Query deal {deal_id} with federated trades field")
    print_test("Federation: Deal type extended with trades field from trading-svc")
    
    query_template = """
    query {
        deals {
            id
            amount
            borrower
            status
            trades {
                id
                dealId
                amount
                price
                side
                status
            }
        }
    }
    """
    
    print_progress(f"Querying deals via gateway to get deal {deal_id} with trades...")
    try:
        transport = AIOHTTPTransport(url=GRAPHQL_URL)
        async with Client(transport=transport, fetch_schema_from_transport=False) as session:
            query = gql(query_template)
            result = await session.execute(query)
            
            if isinstance(result, dict) and "deals" in result:
                deals = result["deals"]
                # Find the specific deal we're interested in
                target_deal = None
                for deal in deals:
                    if deal.get("id") == deal_id:
                        target_deal = deal
                        break
                
                if target_deal:
                    if "trades" in target_deal:
                        trades = target_deal["trades"]
                        print_success(f"Federation working: Deal has trades field with {len(trades)} trade(s)")
                        print(f"Deal: {target_deal}")
                        return target_deal
                    else:
                        print_error("Federation not working: Deal missing trades field")
                else:
                    print_progress(f"Deal {deal_id} not found in deals list (may not exist yet)")
            else:
                print_error(f"Unexpected response format: {result}")
    except Exception as e:
        print_error(f"Federation test error: {e}")
        import traceback
        print(f"{Fore.YELLOW}Error details:{Style.RESET_ALL}")
        traceback.print_exc()
    
    return None


async def test_trades_for_deal(deal_id: str, expected_amount: float) -> None:
    """
    End-to-end check that trading-svc is listening to deal events and
    executing trades against those deals via the gateway.

    Flow:
    - A deal with the given deal_id has been created in deals-svc.
    - trading-svc's TradingService listens on Redis \"deals:stream\" for ADD events.
    - When it sees this deal, it generates one or more trades and stores them.
    - We poll the gateway's GraphQL API (trades(dealId: ...)) until:
        * trades appear, and
        * the sum of trade.amount ≈ expected_amount (the deal amount).
    - Then we validate federation by querying the deal with its trades field.
    """
    print_header("Testing Trading Service Workflow via Gateway")
    print_step(f"Verify trades are generated for deal {deal_id}")
    print_test("Trading service executes deals into trades (queried via gateway)")
    
    query_template = """
    query TradesByDeal {
        trades(dealId: "%s") {
            id
            dealId
            amount
            price
            side
            status
        }
    }
    """
    
    max_attempts = 10
    delay_seconds = 1.0
    attempt = 0
    standalone_trades = None
    
    while attempt < max_attempts:
        attempt += 1
        print_progress(f"Attempt {attempt}/{max_attempts}: querying trades via gateway for deal {deal_id}...")
        try:
            transport = AIOHTTPTransport(url=GRAPHQL_URL)
            async with Client(transport=transport, fetch_schema_from_transport=False) as session:
                query = gql(query_template % deal_id)
                result = await session.execute(query)
                
                if isinstance(result, dict) and "trades" in result:
                    trades = result["trades"]
                    if trades:
                        total_amount = sum(t.get("amount", 0.0) for t in trades)
                        print_progress(f"Found {len(trades)} trade(s), total amount={total_amount}")
                        if abs(total_amount - expected_amount) < 0.01:
                            print_success("Trading service generated trades matching deal amount (via gateway)")
                            print(f"Trades: {trades}")
                            standalone_trades = trades
                            break
                        else:
                            print_progress(
                                f"Trades found but amount mismatch (expected {expected_amount}, got {total_amount})"
                            )
                else:
                    print_progress(f"No trades field in response yet: {result}")
        except Exception as e:
            print_progress(f"Error querying gateway: {e}")
        
        await asyncio.sleep(delay_seconds)
    
    if not standalone_trades:
        print_error(
            f"Trading service did not generate matching trades for deal {deal_id} within {max_attempts} attempts"
        )
        return
    
    # Now test federation: query the deal with trades field
    print_step("Validating federation: Query deal with trades field")
    print_test("Federation: Deal.trades field returns same trades")
    
    federation_query = """
    query DealWithTrades {
        deals {
            id
            amount
            borrower
            status
            trades {
                id
                dealId
                amount
                price
                side
                status
            }
        }
    }
    """
    
    try:
        transport = AIOHTTPTransport(url=GRAPHQL_URL)
        async with Client(transport=transport, fetch_schema_from_transport=False) as session:
            result = await session.execute(gql(federation_query))
            
            if isinstance(result, dict) and "deals" in result:
                deals = result["deals"]
                target_deal = None
                for deal in deals:
                    if deal.get("id") == deal_id:
                        target_deal = deal
                        break
                
                if target_deal and "trades" in target_deal:
                    federated_trades = target_deal["trades"]
                    
                    # Check if trades is None (federation not working)
                    if federated_trades is None:
                        print_error(
                            f"Federation partial: Deal.trades field exists but returns null "
                            f"(GraphQL Mesh not resolving federation properly)"
                        )
                        print(f"Note: Standalone query found {len(standalone_trades)} trade(s), "
                              f"but federated field returned null")
                    else:
                        federated_total = sum(t.get("amount", 0.0) for t in federated_trades)
                        
                        # Validate consistency between standalone and federated queries
                        if len(federated_trades) == len(standalone_trades):
                            print_success(
                                f"Federation consistency: Deal has {len(federated_trades)} trade(s) "
                                f"(matches standalone query)"
                            )
                        else:
                            print_error(
                                f"Federation inconsistency: Deal has {len(federated_trades)} trade(s) "
                                f"but standalone query found {len(standalone_trades)}"
                            )
                        
                        # Validate amount
                        if abs(federated_total - expected_amount) < 0.01:
                            print_success(
                                f"Federation validation: Trade amounts match deal amount "
                                f"(total: {federated_total}, expected: {expected_amount})"
                            )
                            print(f"Deal with trades: {target_deal}")
                        else:
                            print_error(
                                f"Federation validation failed: Trade amounts don't match "
                                f"(total: {federated_total}, expected: {expected_amount})"
                            )
                else:
                    print_error("Federation not working: Deal not found or missing trades field")
            else:
                print_error(f"Unexpected response format: {result}")
    except Exception as e:
        print_error(f"Federation validation error: {e}")
        import traceback
        print(f"{Fore.YELLOW}Error details:{Style.RESET_ALL}")
        traceback.print_exc()


async def main() -> None:
    """
    Main test execution for the full workflow via GraphQL Gateway:

    1) Infrastructure checks:
       - Gateway availability
       - Deals service health (Redis, Mongo, Origination)
       - Trading service health (Redis, Mongo, TradingService)

    2) GraphQL operations via gateway:
       - Queries and mutations for deals (with federated trades field)
       - Queries for trades
       - Subscriptions to dealUpdates
       - End-to-end workflow validation with federation testing

    All GraphQL operations go through the unified gateway at port 4000.
    Federation is tested by querying Deal.trades field from trading-svc.
    """
    print_header("Microservices Architecture Test Suite (via Gateway)")
    print(f"Gateway URL: {GATEWAY_URL}")
    print(f"GraphQL URL (Gateway): {GRAPHQL_URL}")
    print(f"Deals Service Health URL: {DEALS_HEALTH_URL}")
    print(f"Trading Service Health URL: {TRADING_HEALTH_URL}")
    print(f"Timeout: {TIMEOUT}s")
    print()
    
    # Check gateway availability first
    print_step("Gateway availability check")
    if not await check_gateway():
        print(f"{Fore.RED}Gateway is not available. Cannot proceed with tests.{Style.RESET_ALL}")
        sys.exit(1)
    
    # Check service availability
    print_step("Deals service availability check")
    if not await check_deals_service():
        print(f"{Fore.YELLOW}Warning: Deals service health check failed, but continuing with gateway tests{Style.RESET_ALL}")
    
    print_step("Trading service availability check")
    if not await check_trading_service():
        print(f"{Fore.YELLOW}Warning: Trading service health check failed, but continuing with gateway tests{Style.RESET_ALL}")
    
    # Test health endpoints
    print_step("Deals health endpoint test")
    await test_deals_health()
    
    print_step("Trading health endpoint test")
    await test_trading_health()
    
    # Test GraphQL queries via gateway
    print_header("Testing GraphQL Queries via Gateway")
    
    print_step("Deals query test via gateway")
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
                trades {
                    id
                    dealId
                    amount
                    price
                    side
                    status
                }
            }
        }
        """,
        "Query all deals with trades (federation) via gateway"
    )
    
    # Test GraphQL mutations via gateway
    print_header("Testing GraphQL Mutations via Gateway")
    
    print_step("Add deal mutation test via gateway")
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
        "Add a new deal via gateway"
    )
    
    # Extract deal ID for deletion test
    deal_id = None
    if add_result and "addDeal" in add_result:
        deal_id = add_result["addDeal"].get("id")
        if deal_id:
            print_progress(f"Created deal with ID: {deal_id}")
    
    # Test reading deals after adding one
    print_step("Deals query after adding test via gateway")
    await test_graphql_query(
        "dealsAfterAdd",
        """
        query {
            deals {
                id
                amount
                borrower
                status
                trades {
                    id
                    dealId
                    amount
                    price
                    side
                    status
                }
            }
        }
        """,
        "Query deals after adding one (with trades) via gateway"
    )
    
    # End-to-end trading workflow: ensure trades are generated for the new deal
    # This test also validates federation by querying the deal with its trades field
    if deal_id:
        print_step("Trading workflow and federation validation test via gateway")
        await test_trades_for_deal(deal_id, expected_amount=250000.0)
    else:
        print_skip("Trading workflow and federation test (no deal ID available)")

    # Test delete mutation if we have a deal ID
    if deal_id:
        print_step("Delete deal mutation test via gateway")
        await test_graphql_mutation(
            "deleteDeal",
            f"""
            mutation {{
                deleteDeal(id: "{deal_id}")
            }}
            """,
            f"Delete deal with ID: {deal_id} via gateway"
        )
        
        # Test reading deals after deletion
        print_step("Deals query after deletion test via gateway")
        await test_graphql_query(
            "dealsAfterDelete",
            """
            query {
                deals {
                    id
                    amount
                    borrower
                    trades {
                        id
                        dealId
                        amount
                        status
                    }
                }
            }
            """,
            "Query deals after deleting one (with trades) via gateway"
        )
    else:
        print_skip("Delete deal mutation test (no deal ID available)")
    
    # Test subscription via gateway
    print_step("GraphQL subscription test via gateway")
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
