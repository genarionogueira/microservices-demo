#!/bin/sh
set -e

echo "========================================="
echo "Gateway Startup Orchestration"
echo "========================================="
echo ""

# Configuration
MAX_WAIT_TIME=30  # Maximum time to wait for services
CHECK_INTERVAL=2  # How often to check for services

# Function to check if a service is available
check_service() {
    SERVICE_NAME=$1
    SERVICE_URL=$2
    
    echo "Checking $SERVICE_NAME at $SERVICE_URL..."
    
    # Try to connect with timeout (use -O- to do GET request, not HEAD)
    if wget -q -O- --timeout=2 --tries=1 "$SERVICE_URL" >/dev/null 2>&1; then
        echo "✓ $SERVICE_NAME is available"
        return 0
    else
        echo "✗ $SERVICE_NAME is not available"
        return 1
    fi
}

# Track which services are available
AVAILABLE_SERVICES=""
DEALS_AVAILABLE=0
TRADING_AVAILABLE=0

echo "Step 1: Checking service availability..."
echo "----------------------------------------"

# Check deals service
if check_service "deals-svc" "http://deals-svc:8000/health"; then
    DEALS_AVAILABLE=1
    AVAILABLE_SERVICES="$AVAILABLE_SERVICES deals"
fi

# Check trading service
if check_service "trading-svc" "http://trading-svc:8000/health"; then
    TRADING_AVAILABLE=1
    AVAILABLE_SERVICES="$AVAILABLE_SERVICES trading"
fi

AVAILABLE_COUNT=$((DEALS_AVAILABLE + TRADING_AVAILABLE))

echo ""
echo "Service availability: $AVAILABLE_COUNT/2"
echo "Available services:$AVAILABLE_SERVICES"
echo ""

# Check if we have minimum required services
MIN_SERVICES=${REQUIRE_MIN_SERVICES:-1}

if [ "$AVAILABLE_COUNT" -lt "$MIN_SERVICES" ]; then
    echo "⚠ WARNING: Only $AVAILABLE_COUNT service(s) available (minimum: $MIN_SERVICES)"
    echo ""
    echo "Waiting up to ${MAX_WAIT_TIME}s for more services to become available..."
    
    WAITED=0
    while [ "$WAITED" -lt "$MAX_WAIT_TIME" ]; do
        sleep "$CHECK_INTERVAL"
        WAITED=$((WAITED + CHECK_INTERVAL))
        
        # Re-check services (redirect check output to avoid clutter)
        if [ "$DEALS_AVAILABLE" -eq 0 ]; then
            if wget -q -O- --timeout=2 --tries=1 "http://deals-svc:8000/health" >/dev/null 2>&1; then
                DEALS_AVAILABLE=1
                AVAILABLE_SERVICES="$AVAILABLE_SERVICES deals"
                AVAILABLE_COUNT=$((AVAILABLE_COUNT + 1))
                echo "✓ deals-svc is now available"
            fi
        fi
        
        if [ "$TRADING_AVAILABLE" -eq 0 ]; then
            if wget -q -O- --timeout=2 --tries=1 "http://trading-svc:8000/health" >/dev/null 2>&1; then
                TRADING_AVAILABLE=1
                AVAILABLE_SERVICES="$AVAILABLE_SERVICES trading"
                AVAILABLE_COUNT=$((AVAILABLE_COUNT + 1))
                echo "✓ trading-svc is now available"
            fi
        fi
        
        if [ "$AVAILABLE_COUNT" -ge "$MIN_SERVICES" ]; then
            echo "✓ Minimum services now available"
            break
        fi
        
        echo "Still waiting... ($WAITED/${MAX_WAIT_TIME}s)"
    done
    
    if [ "$AVAILABLE_COUNT" -lt "$MIN_SERVICES" ]; then
        echo ""
        echo "✗ ERROR: Could not reach minimum required services"
        echo "  Required: $MIN_SERVICES"
        echo "  Available: $AVAILABLE_COUNT"
        echo ""
        echo "Gateway cannot start. Please ensure services are running."
        exit 1
    fi
fi

echo ""
echo "Step 2: Generating mesh configuration..."
echo "----------------------------------------"

# Generate mesh.config.ts with only available services
cat > mesh.config.ts << 'EOF'
import {
  loadGraphQLHTTPSubgraph,
  defineConfig as defineComposeConfig,
} from "@graphql-mesh/compose-cli";

// Auto-generated at startup based on available services
// Generated: $(date -u +"%Y-%m-%dT%H:%M:%SZ")

export const composeConfig = defineComposeConfig({
  subgraphs: [
EOF

# Add deals subgraph if available
if [ "$DEALS_AVAILABLE" -eq 1 ]; then
    cat >> mesh.config.ts << 'EOF'
    {
      sourceHandler: loadGraphQLHTTPSubgraph("deals", {
        endpoint: "http://deals-svc:8000/graphql",
        webSocketEndpoint: "ws://deals-svc:8000/graphql",
        useGETForQueries: false,
      }),
    },
EOF
fi

# Add trading subgraph if available
if [ "$TRADING_AVAILABLE" -eq 1 ]; then
    cat >> mesh.config.ts << 'EOF'
    {
      sourceHandler: loadGraphQLHTTPSubgraph("trading", {
        endpoint: "http://trading-svc:8000/graphql",
        useGETForQueries: false,
      }),
    },
EOF
fi

# Close the configuration
cat >> mesh.config.ts << 'EOF'
  ],
});
EOF

echo "✓ Generated mesh.config.ts with $AVAILABLE_COUNT service(s)"
echo ""

echo "Step 3: Composing initial supergraph..."
echo "----------------------------------------"

# Attempt composition with available services
if npx mesh-compose -o supergraph.graphql; then
    echo "✓ Initial supergraph composed successfully"
else
    echo "✗ Initial composition failed"
    
    # Create a minimal fallback schema if composition fails
    echo "Creating fallback minimal schema..."
    cat > supergraph.graphql << 'EOF'
schema {
  query: Query
}

type Query {
  _service: String
}
EOF
    echo "✓ Fallback schema created"
fi

echo ""
echo "Step 4: Starting gateway processes..."
echo "----------------------------------------"

# Start the schema poller in the background
echo "Starting schema poller..."
node schema-poller.js &
POLLER_PID=$!
echo "✓ Schema poller started (PID: $POLLER_PID)"

# Give the poller a moment to initialize
sleep 1

# Start the Hive Gateway in the foreground
echo "Starting Hive Gateway..."
echo ""
echo "========================================="
echo "Gateway Ready"
echo "========================================="
echo "Available services:$AVAILABLE_SERVICES"
echo "Gateway endpoint: http://0.0.0.0:4000/graphql"
echo "Schema poller: Running (PID: $POLLER_PID)"
echo "========================================="
echo ""

# Function to handle shutdown
cleanup() {
    echo ""
    echo "Shutting down gracefully..."
    if [ -n "$POLLER_PID" ]; then
        echo "Stopping schema poller (PID: $POLLER_PID)..."
        kill -TERM "$POLLER_PID" 2>/dev/null || true
    fi
    exit 0
}

# Trap signals for graceful shutdown
trap cleanup SIGTERM SIGINT

# Start gateway in foreground
# This will keep the container running
npx hive-gateway supergraph &
GATEWAY_PID=$!

# Wait for both processes
wait $GATEWAY_PID

