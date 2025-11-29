# GraphQL Subscriptions Limitation

## Status: Known Limitation

### Issue

WebSocket subscriptions do not work through the Hive Gateway when using Apollo Federation with composed supergraphs.

**Error**: `Cannot return null for non-nullable field Subscription.dealUpdates`  
**Code**: `DOWNSTREAM_SERVICE_ERROR`

### Root Cause

Apollo Federation and Hive Gateway's supergraph architecture were designed primarily for HTTP-based operations (queries and mutations). While the Subscription type is included in the composed supergraph schema, the gateway cannot establish and maintain persistent WebSocket connections to subgraphs at runtime because:

1. The `supergraph.graphql` file contains static schema composition only
2. No runtime connection information for WebSocket endpoints
3. Subscriptions require persistent bidirectional connections, not request/response

### What Works

✅ **Queries**: All queries work through the gateway, including federated queries  
✅ **Mutations**: All mutations work through the gateway  
✅ **Federation**: `Deal.trades` field returns data correctly (15/16 tests passing)  
❌ **Subscriptions**: Do not work through the gateway  

### Workaround

**Option 1: Direct Connection (Recommended)**

Clients should connect directly to the deals service for subscriptions:

```typescript
// For queries and mutations - use gateway
const gatewayClient = new GraphQLClient('http://localhost:4000/graphql');

// For subscriptions - connect directly to deals-svc
const subscriptionClient = createClient({
  url: 'ws://localhost:8001/graphql', // Direct to deals-svc
});
```

**Option 2: Server-Sent Events (SSE)**

Convert subscriptions to use HTTP-based Server-Sent Events instead of WebSocket. Hive Gateway supports SSE subscriptions.

**Option 3: Separate Subscription Gateway**

Deploy a dedicated subscription gateway that connects directly to services, separate from the Federation gateway.

### Files Modified (Attempted Fixes)

- `gateway/mesh.config.ts` - Added `webSocketEndpoint` configuration
- `gateway/gateway.config.ts` - Added subgraph subscriptions configuration  
- `gateway/Dockerfile` - Updated to copy gateway.config.ts

These changes don't resolve the issue due to architectural limitations.

### Test Results

- **Total Tests**: 16
- **Passing**: 15 ✅
- **Failing**: 1 ❌ (Subscription test via gateway)

All core functionality works except subscriptions through the gateway.

### Future Considerations

1. **Apollo Router**: Apollo's official Router may have better subscription support
2. **GraphQL Yoga**: Alternative gateway with native subscription support
3. **Architecture Change**: Consider whether federation is needed for subscriptions-heavy applications

### Recommendation

For this project, use **Option 1 (Direct Connection)** since:
- Subscriptions are only in the deals service
- Client applications can easily connect to two endpoints
- No code changes needed in services
- Maintains all Federation benefits for queries/mutations

### Testing

To test subscriptions directly on deals-svc:

```bash
# WebSocket URL for direct connection
ws://localhost:8001/graphql

# Test subscription
subscription {
  dealUpdates {
    eventType
    deal {
      id
      amount
      borrower
    }
  }
}
```

Expected: Messages received every 5 seconds as deals are generated.

### Related Documentation

- [MIGRATION_SUMMARY.md](./MIGRATION_SUMMARY.md) - Hive Gateway migration details
- [FEDERATION_GUIDE.md](./FEDERATION_GUIDE.md) - Federation implementation
- [Hive Gateway Subscriptions](https://the-guild.dev/graphql/hive/docs/gateway/subscriptions)


