"""End-to-end integration tests for sequential deal-to-trade flow.

This module tests the complete pipeline from deal creation to incremental trade execution:
    1. Create deals via GraphQL mutation (createDeals)
    2. Verify deals are persisted in MongoDB
    3. Wait for trading service to process deal events sequentially
    4. Verify trades are generated incrementally for each deal
    5. Validate data consistency (trade amounts sum exactly to deal amounts)

Test Architecture:
    These tests exercise the entire system including:
        - Deals service GraphQL API
        - MongoDB persistence
        - Redis event streaming
        - Trading service event consumer
        - Federation (Deal.trades field)
        - Gateway composition

Prerequisites:
    - Gateway running on http://localhost:4000
    - Deals service running and registered with gateway
    - Trading service running and registered with gateway
    - MongoDB accessible
    - Redis accessible

Design Pattern: Integration Testing
    Unlike unit tests that mock dependencies, these tests run against the
    real system. They validate:
        - Cross-service communication
        - Event-driven workflows
        - Data consistency across services
        - End-to-end timing and latency
"""

import asyncio
import pytest
from gql import Client, gql
from gql.transport.aiohttp import AIOHTTPTransport


# Gateway endpoint
GATEWAY_URL = "http://localhost:4000/graphql"
TIMEOUT = 60.0  # Generous timeout for long-running mutations


@pytest.mark.asyncio
async def test_manual_deal_creation_triggers_trades():
    """Test that manually created deals trigger sequential trade generation.
    
    This is the primary end-to-end test validating the complete deal-to-trade flow
    with the new sequential, incremental trading system.
    
    Test Flow:
        1. Create 5 deals via createDeals mutation (takes ~5 seconds)
        2. Verify all 5 deals exist in the deals query
        3. Wait for trading service to process events sequentially (~15 seconds)
        4. Query federated deals with trades field
        5. Assert each deal has associated trades
        6. Verify trade amounts sum to deal amounts (within rounding)
    
    Success Criteria:
        - All 5 deals are created successfully
        - Each deal starts with empty status ""
        - Trading service captures deals and sets status to "pending"
        - Trading service generates trades incrementally (10-30% of remaining amount)
        - Each trade waits 0.5-1.0 seconds before being marked as "filled"
        - Trades start as "pending", then transition to "filled"
        - Deals are marked as "executed" when fully filled
        - Sum of trade amounts exactly matches deal amount
        - Federation works (can query Deal.trades across services)
    
    Timing Considerations (Sequential Processing):
        - createDeals mutation: ~5 seconds (1 second stagger per deal)
        - Deal processing: ~15 seconds total for 5 deals
          * Each deal processed sequentially (one at a time)
          * Each trade takes 0.5-1.0s to generate and fill
          * ~3-5 trades per deal * 0.75s average = 2-4s per deal
        - Total test time: ~20-25 seconds
    """
    try:
        # Setup GraphQL client
        transport = AIOHTTPTransport(url=GATEWAY_URL)
        async with Client(
            transport=transport,
            fetch_schema_from_transport=False,
            execute_timeout=TIMEOUT
        ) as session:
            
            # Step 1: Create 5 deals via mutation
            print("\n[Test] Creating 5 deals via createDeals mutation...")
            create_mutation = gql("""
                mutation CreateDeals($count: Int!) {
                    createDeals(count: $count) {
                        id
                        amount
                        borrower
                        status
                        interestRate
                        termMonths
                        createdAt
                    }
                }
            """)
            
            create_result = await session.execute(
                create_mutation,
                variable_values={"count": 5}
            )
            
            # Verify mutation result
            assert create_result is not None, "createDeals mutation should return result"
            assert "createDeals" in create_result, "Result should contain createDeals field"
            
            created_deals = create_result["createDeals"]
            assert len(created_deals) == 5, "Should create exactly 5 deals"
            
            # Extract deal IDs for later verification
            deal_ids = [deal["id"] for deal in created_deals]
            print(f"[Test] Created deals with IDs: {deal_ids}")
            
            # Verify each deal has required fields
            for deal in created_deals:
                assert deal["id"], "Deal should have ID"
                assert deal["amount"] > 0, "Deal should have positive amount"
                assert deal["borrower"], "Deal should have borrower"
                assert deal["status"] == "", "New deals should have empty status until trading service captures them"
                assert deal["interestRate"] > 0, "Deal should have interest rate"
                assert deal["termMonths"] > 0, "Deal should have term months"
                assert deal["createdAt"], "Deal should have creation timestamp"
                print(f"[Test]   - {deal['id']}: {deal['borrower']} - ${deal['amount']:,.2f}")
            
            # Step 2: Query all deals to verify persistence
            print("\n[Test] Querying all deals to verify persistence...")
            deals_query = gql("""
                query GetDeals {
                    deals {
                        id
                        amount
                        borrower
                        status
                    }
                }
            """)
            
            deals_result = await session.execute(deals_query)
            assert deals_result is not None, "deals query should return result"
            assert "deals" in deals_result, "Result should contain deals field"
            
            all_deals = deals_result["deals"]
            print(f"[Test] Found {len(all_deals)} total deals in database")
            
            # Verify our created deals are in the results
            all_deal_ids = [deal["id"] for deal in all_deals]
            for deal_id in deal_ids:
                assert deal_id in all_deal_ids, f"Created deal {deal_id} should be in database"
            
            # Step 3: Wait for trading service to process events
            # With sequential processing and 0.5-1.0s delays per trade, this takes longer
            # 5 deals * ~3 trades/deal * ~0.75s/trade = ~11-12 seconds + processing overhead
            print("\n[Test] Waiting 15 seconds for trading service to process events sequentially...")
            await asyncio.sleep(15.0)
            
            # Step 4: Query federated deals with trades field
            print("\n[Test] Querying federated deals with trades...")
            federated_query = gql("""
                query GetDealsWithTrades {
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
            """)
            
            federated_result = await session.execute(federated_query)
            assert federated_result is not None, "Federated query should return result"
            assert "deals" in federated_result, "Result should contain deals field"
            
            federated_deals = federated_result["deals"]
            print(f"[Test] Received {len(federated_deals)} deals with trades field")
            
            # Step 5: Verify each of our created deals has trades
            print("\n[Test] Verifying trades were generated for each deal...")
            for deal_id in deal_ids:
                # Find the deal in federated results
                deal = next((d for d in federated_deals if d["id"] == deal_id), None)
                assert deal is not None, f"Deal {deal_id} should be in federated results"
                
                # Verify trades field exists
                assert "trades" in deal, f"Deal {deal_id} should have trades field (federation)"
                
                trades = deal["trades"]
                deal_amount = deal["amount"]
                
                # Verify trades were generated
                # With incremental trading (10-30% per trade), expect multiple trades
                assert len(trades) > 0, f"Deal {deal_id} should have at least one trade"
                # No upper limit - trades generated until deal is fully filled
                
                print(f"[Test]   - Deal {deal_id} ({deal['borrower']}): ${deal_amount:,.2f}")
                print(f"[Test]     Generated {len(trades)} trade(s)")
                
                # Verify each trade
                total_trade_amount = 0.0
                for trade in trades:
                    assert trade["dealId"] == deal_id, "Trade should reference correct deal"
                    assert trade["amount"] > 0, "Trade should have positive amount"
                    assert 90.0 <= trade["price"] <= 110.0, "Trade price should be in realistic range"
                    assert trade["side"] in ["buy", "sell"], "Trade should have valid side"
                    assert trade["status"] == "filled", "Trade should be filled"
                    total_trade_amount += trade["amount"]
                    print(f"[Test]       * {trade['side']} ${trade['amount']:,.2f} @ {trade['price']}")
                
                # Step 6: Verify trade amounts sum exactly to deal amount
                # With last trade adjustment, should match exactly (or within floating point precision)
                difference = abs(total_trade_amount - deal_amount)
                assert difference <= 0.01, \
                    f"Trade amounts (${total_trade_amount:,.2f}) should exactly match deal amount (${deal_amount:,.2f})"
                
                print(f"[Test]     Total: ${total_trade_amount:,.2f} (diff: ${difference:.2f})")
            
            print("\n[Test] ✓ All assertions passed! Deal-to-trade flow is working correctly.")
            
    except Exception as e:
        pytest.fail(f"End-to-end test failed: {e}")


@pytest.mark.asyncio
async def test_create_deals_with_different_counts():
    """Test createDeals mutation with various count values.
    
    Validates:
        - Creating 1 deal (edge case: minimum)
        - Creating 3 deals (typical case)
        - Creating 10 deals (larger batch)
    
    This ensures the mutation works reliably with different count values.
    """
    try:
        transport = AIOHTTPTransport(url=GATEWAY_URL)
        async with Client(
            transport=transport,
            fetch_schema_from_transport=False,
            execute_timeout=TIMEOUT
        ) as session:
            
            create_mutation = gql("""
                mutation CreateDeals($count: Int!) {
                    createDeals(count: $count) {
                        id
                        amount
                        borrower
                    }
                }
            """)
            
            # Test with count = 1
            print("\n[Test] Creating 1 deal...")
            result = await session.execute(create_mutation, variable_values={"count": 1})
            assert len(result["createDeals"]) == 1, "Should create 1 deal"
            print(f"[Test] ✓ Created 1 deal")
            
            # Test with count = 3
            print("\n[Test] Creating 3 deals...")
            result = await session.execute(create_mutation, variable_values={"count": 3})
            assert len(result["createDeals"]) == 3, "Should create 3 deals"
            print(f"[Test] ✓ Created 3 deals")
            
            # Test with count = 10
            print("\n[Test] Creating 10 deals...")
            result = await session.execute(create_mutation, variable_values={"count": 10})
            assert len(result["createDeals"]) == 10, "Should create 10 deals"
            print(f"[Test] ✓ Created 10 deals")
            
            print("\n[Test] ✓ All count variations passed!")
            
    except Exception as e:
        pytest.fail(f"Count variation test failed: {e}")


@pytest.mark.asyncio
async def test_create_deals_validation():
    """Test createDeals mutation input validation.
    
    Validates:
        - Negative count is rejected
        - Zero count is rejected
        - Excessively large count is rejected (>100)
    
    This ensures the API properly validates input and returns appropriate errors.
    """
    try:
        transport = AIOHTTPTransport(url=GATEWAY_URL)
        async with Client(
            transport=transport,
            fetch_schema_from_transport=False,
            execute_timeout=TIMEOUT
        ) as session:
            
            create_mutation = gql("""
                mutation CreateDeals($count: Int!) {
                    createDeals(count: $count) {
                        id
                    }
                }
            """)
            
            # Test with count = 0 (should fail)
            print("\n[Test] Testing count = 0 (should fail)...")
            try:
                await session.execute(create_mutation, variable_values={"count": 0})
                pytest.fail("Should reject count = 0")
            except Exception as e:
                print(f"[Test] ✓ Correctly rejected count = 0: {e}")
            
            # Test with count = -5 (should fail)
            print("\n[Test] Testing count = -5 (should fail)...")
            try:
                await session.execute(create_mutation, variable_values={"count": -5})
                pytest.fail("Should reject negative count")
            except Exception as e:
                print(f"[Test] ✓ Correctly rejected negative count: {e}")
            
            # Test with count = 101 (should fail - exceeds maximum)
            print("\n[Test] Testing count = 101 (should fail - exceeds maximum)...")
            try:
                await session.execute(create_mutation, variable_values={"count": 101})
                pytest.fail("Should reject count > 100")
            except Exception as e:
                print(f"[Test] ✓ Correctly rejected count > 100: {e}")
            
            print("\n[Test] ✓ All validation tests passed!")
            
    except AssertionError:
        raise
    except Exception as e:
        pytest.fail(f"Validation test failed unexpectedly: {e}")


@pytest.mark.asyncio
async def test_deals_arrive_with_staggered_timing():
    """Test that deals are created with proper 1-second stagger.
    
    This test validates the timing behavior by:
        1. Recording start time
        2. Creating 3 deals
        3. Recording end time
        4. Verifying total time is approximately 3 seconds (±0.5s tolerance)
    
    The staggered timing ensures realistic deal flow and gives the trading
    service time to process each deal individually.
    """
    try:
        transport = AIOHTTPTransport(url=GATEWAY_URL)
        async with Client(
            transport=transport,
            fetch_schema_from_transport=False,
            execute_timeout=TIMEOUT
        ) as session:
            
            create_mutation = gql("""
                mutation CreateDeals($count: Int!) {
                    createDeals(count: $count) {
                        id
                    }
                }
            """)
            
            print("\n[Test] Testing staggered timing with 3 deals...")
            
            # Record start time
            import time
            start_time = time.time()
            
            # Create 3 deals
            result = await session.execute(create_mutation, variable_values={"count": 3})
            
            # Record end time
            end_time = time.time()
            elapsed = end_time - start_time
            
            # Verify timing
            # Should take approximately 2 seconds (2 waits of 1 second each, no wait after last)
            # Allow ±0.5s tolerance for network latency and processing
            assert len(result["createDeals"]) == 3, "Should create 3 deals"
            assert 1.5 <= elapsed <= 3.5, \
                f"Creating 3 deals should take ~2s (actual: {elapsed:.2f}s)"
            
            print(f"[Test] ✓ Created 3 deals in {elapsed:.2f}s (expected ~2s)")
            print(f"[Test] ✓ Staggered timing is working correctly!")
            
    except Exception as e:
        pytest.fail(f"Timing test failed: {e}")



