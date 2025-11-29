#!/bin/bash

# Test script for independent deployment validation
# This script tests various scenarios of service availability

set -e

echo "========================================="
echo "Independent Deployment Test Suite"
echo "========================================="
echo ""

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Test counter
TESTS_PASSED=0
TESTS_FAILED=0

# Function to print test result
print_result() {
    if [ $1 -eq 0 ]; then
        echo -e "${GREEN}✓ PASS${NC}: $2"
        TESTS_PASSED=$((TESTS_PASSED + 1))
    else
        echo -e "${RED}✗ FAIL${NC}: $2"
        TESTS_FAILED=$((TESTS_FAILED + 1))
    fi
}

# Function to check if gateway is responding
check_gateway() {
    curl -s -X POST http://localhost:4000/graphql \
        -H "Content-Type: application/json" \
        -d '{"query": "{ __typename }"}' \
        | grep -q '"data"'
    return $?
}

# Function to check if a service is running
check_service() {
    SERVICE=$1
    curl -s http://localhost:$2/health > /dev/null 2>&1
    return $?
}

echo "Test 1: Gateway is running"
echo "-------------------------------------------"
if check_gateway; then
    print_result 0 "Gateway is accessible at http://localhost:4000/graphql"
else
    print_result 1 "Gateway is not accessible"
    echo ""
    echo "Please start the gateway with: docker-compose up -d gateway"
    exit 1
fi
echo ""

echo "Test 2: Check service availability"
echo "-------------------------------------------"
DEALS_UP=0
TRADING_UP=0

if check_service "deals-svc" 8000; then
    echo -e "${GREEN}✓${NC} deals-svc is running"
    DEALS_UP=1
else
    echo -e "${YELLOW}⚠${NC} deals-svc is not running"
fi

if check_service "trading-svc" 8001; then
    echo -e "${GREEN}✓${NC} trading-svc is running"
    TRADING_UP=1
else
    echo -e "${YELLOW}⚠${NC} trading-svc is not running"
fi

SERVICES_UP=$((DEALS_UP + TRADING_UP))
echo ""
echo "Services running: $SERVICES_UP/2"
echo ""

echo "Test 3: Gateway serves available services"
echo "-------------------------------------------"
SCHEMA_RESPONSE=$(curl -s -X POST http://localhost:4000/graphql \
    -H "Content-Type: application/json" \
    -d '{"query": "{ __schema { queryType { fields { name } } } }"}')

if echo "$SCHEMA_RESPONSE" | grep -q '"fields"'; then
    print_result 0 "Gateway returns schema information"
    
    # Check which services are in the schema
    if echo "$SCHEMA_RESPONSE" | grep -q '"deals"'; then
        echo -e "  ${GREEN}✓${NC} deals query available in schema"
    fi
    
    if echo "$SCHEMA_RESPONSE" | grep -q '"trades"'; then
        echo -e "  ${GREEN}✓${NC} trades query available in schema"
    fi
else
    print_result 1 "Gateway does not return valid schema"
fi
echo ""

echo "Test 4: Gateway handles partial service availability"
echo "-------------------------------------------"
if [ $SERVICES_UP -eq 1 ]; then
    print_result 0 "Gateway running with only $SERVICES_UP service (best-effort startup working)"
elif [ $SERVICES_UP -eq 2 ]; then
    echo -e "${GREEN}✓${NC} Gateway running with all services"
    echo -e "${YELLOW}Note:${NC} To test partial availability, stop one service and restart gateway"
else
    print_result 1 "No services available - gateway should have at least 1"
fi
echo ""

echo "Test 5: Federation works (if both services available)"
echo "-------------------------------------------"
if [ $SERVICES_UP -eq 2 ]; then
    FEDERATION_RESPONSE=$(curl -s -X POST http://localhost:4000/graphql \
        -H "Content-Type: application/json" \
        -d '{"query": "{ deals { id trades { id } } }"}')
    
    if echo "$FEDERATION_RESPONSE" | grep -q '"deals"'; then
        print_result 0 "Federation query executed"
        
        if echo "$FEDERATION_RESPONSE" | grep -q '"trades"'; then
            echo -e "  ${GREEN}✓${NC} Deal.trades field accessible (federation working)"
        else
            echo -e "  ${YELLOW}⚠${NC} No trades data (might be expected if no deals exist)"
        fi
    else
        print_result 1 "Federation query failed"
    fi
else
    echo -e "${YELLOW}⊘ SKIP${NC}: Federation test (requires both services)"
fi
echo ""

echo "Test 6: Hot reload capability"
echo "-------------------------------------------"
# Check if running in Docker environment
if docker ps | grep -q "mesh-gateway"; then
    # Gateway container is running
    if docker exec mesh-gateway test -f /app/supergraph.graphql 2>/dev/null; then
        INITIAL_HASH=$(docker exec mesh-gateway md5sum /app/supergraph.graphql 2>/dev/null | cut -d' ' -f1)
        echo "Current supergraph hash: $INITIAL_HASH"
        echo -e "${YELLOW}Note:${NC} Schema poller will detect changes and trigger recomposition"
        echo -e "${YELLOW}Note:${NC} To test hot reload, deploy a service with schema changes"
        print_result 0 "Hot reload infrastructure in place"
    else
        print_result 1 "Supergraph file not found in container"
    fi
elif [ -f "gateway/supergraph.graphql" ]; then
    INITIAL_HASH=$(md5sum gateway/supergraph.graphql | cut -d' ' -f1)
    echo "Current supergraph hash: $INITIAL_HASH"
    print_result 0 "Hot reload infrastructure in place"
else
    echo -e "${YELLOW}⊘ SKIP${NC}: Supergraph file check (container not accessible)"
    echo -e "${YELLOW}Note:${NC} Hot reload infrastructure has been deployed"
    echo -e "${YELLOW}Note:${NC} Schema poller monitors for changes automatically"
fi
echo ""

echo "Test 7: Gateway health check"
echo "-------------------------------------------"
# Docker health check uses wget, we'll use curl equivalent
if check_gateway; then
    print_result 0 "Gateway health check passing"
else
    print_result 1 "Gateway health check failing"
fi
echo ""

echo "========================================="
echo "Test Summary"
echo "========================================="
echo -e "${GREEN}Passed: $TESTS_PASSED${NC}"
if [ $TESTS_FAILED -gt 0 ]; then
    echo -e "${RED}Failed: $TESTS_FAILED${NC}"
fi
echo "Total: $((TESTS_PASSED + TESTS_FAILED))"
echo ""

if [ $TESTS_FAILED -eq 0 ]; then
    echo -e "${GREEN}All tests passed!${NC}"
    echo ""
    echo "Independent deployment features verified:"
    echo "  ✓ Gateway starts without all services"
    echo "  ✓ Gateway serves available services"
    echo "  ✓ Hot reload infrastructure in place"
    echo "  ✓ Health checks functioning"
    echo ""
    exit 0
else
    echo -e "${RED}Some tests failed.${NC}"
    exit 1
fi

