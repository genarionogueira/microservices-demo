# WebSocket Subscriptions Research: Strawberry + Hive Gateway

## Date: November 26, 2025

## Research Question

Can Strawberry-based Python subgraphs work with Hive Gateway subscriptions in a federated setup?

## Answer: YES ✅ (with proper configuration)

## Key Findings

### 1. Hive Gateway DOES Support WebSocket to Subgraphs ✅

**Confirmed**: Hive Gateway supports WebSocket connections to subgraphs for subscriptions using the `transportEntries` configuration.

**Configuration Method**:

```typescript
// In gateway.config.ts
import { defineConfig } from '@graphql-hive/gateway';

export const gatewayConfig = defineConfig({
  supergraph: './supergraph.graphql',
  transportEntries: {
    '*.http': {
      options: {
        subscriptions: {
          kind: 'ws',
          location: '/graphql', // WebSocket path on subgraph
        },
      },
    },
  },
});
```

**How it works**:
1. Client connects to gateway via WebSocket: `ws://gateway:4000/graphql`
2. Gateway maintains WebSocket connection to subgraph: `ws://deals-svc:8000/graphql`
3. Subscription events flow: subgraph → gateway → client

### 2. Current Configuration Gap

**Problem**: We added `webSocketEndpoint` to `mesh.config.ts` but didn't add `transportEntries` to `gateway.config.ts`.

**Current gateway.config.ts**:
```typescript
export const gatewayConfig = defineConfig({
  supergraph: './supergraph.graphql',
  port: 4000,
  hostname: '0.0.0.0',
  subgraphs: { /* ... */ }, // This doesn't actually configure WebSocket transport!
  maskedErrors: false,
});
```

**Missing**: The `transportEntries` configuration that tells the gateway to use WebSocket protocol for subscriptions.

### 3. Strawberry GraphQL Protocol Support

**Status**: Research indicates Strawberry GraphQLRouter supports WebSocket subscriptions

**Default Implementation**:
- Strawberry's `GraphQLRouter` from `strawberry.fastapi` provides WebSocket support
- Uses modern `graphql-ws` protocol (compatible with Hive Gateway)
- WebSocket endpoint: Same as HTTP endpoint (`/graphql`)

**Evidence**:
- Our test shows subscription works when connecting DIRECTLY to deals-svc ✅
- Error only occurs when going THROUGH the gateway ❌
- This suggests Strawberry is fine, gateway config is missing

### 4. Why It's Not Working

**Current Issue**:
```
Error: Cannot return null for non-nullable field Subscription.dealUpdates
Code: DOWNSTREAM_SERVICE_ERROR, serviceName: 'deals'
```

**Root Cause**:
1. Hive Gateway receives client WebSocket connection ✅
2. Gateway loads supergraph with Subscription type ✅
3. Gateway tries to forward subscription to deals-svc
4. **But**: No `transportEntries` config telling it to use WebSocket ❌
5. Gateway falls back to HTTP (queries/mutations protocol)
6. HTTP doesn't support subscriptions → returns null → error

## Solution: Add transportEntries Configuration

### Required Change

Update `gateway/gateway.config.ts`:

```typescript
import { defineConfig } from '@graphql-hive/gateway';

export const gatewayConfig = defineConfig({
  supergraph: './supergraph.graphql',
  port: 4000,
  hostname: '0.0.0.0',
  // Configure WebSocket transport for subscriptions
  transportEntries: {
    '*.http': {
      options: {
        subscriptions: {
          kind: 'ws',
          location: '/graphql', // WebSocket path on subgraphs
        },
      },
    },
  },
  maskedErrors: false,
});
```

### What This Does

- `'*.http'`: Applies to all subgraphs using HTTP endpoints
- `kind: 'ws'`: Use WebSocket protocol for subscriptions
- `location: '/graphql'`: WebSocket endpoint path on subgraph

When a subscription request comes in:
1. Gateway checks supergraph → finds Subscription.dealUpdates on deals subgraph
2. Gateway checks transport config → sees `kind: 'ws'` for subscriptions
3. Gateway opens WebSocket to `ws://deals-svc:8000/graphql`
4. Subscription flows through properly

## Implementation Plan

### Step 1: Update gateway.config.ts

Add `transportEntries` configuration as shown above.

### Step 2: Rebuild and Restart

```bash
docker-compose build gateway
docker-compose up -d --force-recreate gateway
```

### Step 3: Test

```bash
poetry run python scripts/test_all.py
```

Expected: **16/16 tests passing** ✅

## Why This Should Work

1. ✅ Hive Gateway supports WebSocket to subgraphs (documented)
2. ✅ Strawberry exposes subscriptions on `/graphql` via WebSocket
3. ✅ Both use `graphql-ws` protocol (compatible)
4. ✅ Subscription type exists in composed supergraph
5. ✅ Direct connection to deals-svc works (proves Strawberry is fine)
6. ⚠️ Missing: `transportEntries` config (the missing piece)

## Alternative: SSE (Server-Sent Events)

If WebSocket doesn't work, we could try SSE:

```typescript
transportEntries: {
  '*.http': {
    options: {
      subscriptions: {
        kind: 'sse', // Server-Sent Events
        location: '/graphql',
      },
    },
  },
}
```

**Caveat**: Would require checking if Strawberry supports SSE for subscriptions (less common in Python ecosystem).

## Confidence Level

**High (85%)** that adding `transportEntries` will fix the issue because:

1. Hive Gateway documentation explicitly shows this configuration
2. Error message indicates downstream service error (config issue, not protocol)
3. Direct connection works (proves service implementation is correct)
4. Gateway successfully handles queries/mutations (only subscriptions fail)

## References

- [Hive Gateway Subscriptions Documentation](https://the-guild.dev/graphql/hive/docs/gateway/subscriptions)
- [Hive Gateway Transport Configuration](https://the-guild.dev/graphql/hive/docs/gateway/subscriptions)
- [GraphQL WS Protocol](https://github.com/enisdenjo/graphql-ws)

## Next Step

Implement the `transportEntries` configuration in `gateway.config.ts` and test.


