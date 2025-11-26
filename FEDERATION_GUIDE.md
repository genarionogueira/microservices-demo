# GraphQL Federation Implementation Guide

## Overview

This project now uses GraphQL Federation to allow the **trading service** to extend the **Deal entity** with additional fields. This enables you to query deals along with their associated trades in a single federated query.

## Architecture

### Deals Service (deals-svc)
- **Owns** the `Deal` entity with fields: `id`, `amount`, `borrower`, `status`, `interest_rate`, `term_months`, `created_at`, `updated_at`
- Provides entity reference resolution for `Deal` by `id`
- Exposes standard queries: `deals`, mutations: `addDeal`, `deleteDeal`, and subscriptions: `dealUpdates`

### Trading Service (trading-svc)
- **Extends** the `Deal` entity with a `trades` field
- Provides trades for any Deal by querying MongoDB for matching `deal_id`
- Supports optional status filtering on the `trades` field
- Exposes standard queries: `trades`

### Gateway (Hive Gateway v2 + GraphQL Mesh Compose)
- **Composition**: GraphQL Mesh Compose CLI reads subgraph schemas and generates a supergraph
- **Serving**: Hive Gateway v2 serves the composed supergraph with Federation v2 support
- **Features**: Entity resolution, Redis caching, WebSocket subscriptions, hot-reload
- **Architecture**: Two-step process for optimal performance and flexibility

## Using Federation Features

### Query Deal with Trades

```graphql
query {
  deals {
    id
    amount
    borrower
    status
    # Federation extension from trading-svc
    trades {
      id
      amount
      price
      side
      status
      createdAt
    }
  }
}
```

### Query Deal with Filtered Trades

```graphql
query {
  deals {
    id
    amount
    borrower
    # Only get trades with "filled" status
    trades(status: "filled") {
      id
      amount
      price
      side
      status
    }
  }
}
```

### Query Single Deal by Reference

```graphql
query {
  _entities(representations: [{__typename: "Deal", id: "deal-123"}]) {
    ... on Deal {
      id
      amount
      borrower
      trades {
        id
        amount
        status
      }
    }
  }
}
```

## Implementation Details

### Federation Directives

#### deals-svc/resolvers.py
```python
@strawberry.federation.type(keys=["id"])
class Deal:
    id: str
    # ... other fields ...
    
    @classmethod
    async def resolve_reference(cls, id: str, info: Info) -> Optional["Deal"]:
        # Resolve Deal by ID for federation
        ...
```

#### trading-svc/resolvers.py
```python
@strawberry.federation.type(keys=["id"], extend=True)
class Deal:
    """Extended Deal type with trades from trading service."""
    
    id: str = strawberry.federation.field(external=True)
    
    @strawberry.field
    async def trades(
        self,
        info: Info,
        status: Optional[str] = None,
    ) -> List[Trade]:
        # Fetch trades for this deal
        ...
```

### Service Factory

The `create_service()` function in `src/service/factory.py` now accepts:
- `enable_federation: bool = False` - Enable Apollo Federation support
- `additional_types: Optional[List[Type]] = None` - Additional Strawberry types (e.g., extended entities)

Both services set `enable_federation=True` when creating their FastAPI apps.

### Gateway Configuration

The gateway uses **Hive Gateway v2** with **GraphQL Mesh Compose** for Apollo Federation v2 support.

#### mesh.config.ts

Configuration is now in TypeScript format:

```typescript
import {
  loadGraphQLHTTPSubgraph,
  defineConfig as defineComposeConfig,
} from "@graphql-mesh/compose-cli";

export const composeConfig = defineComposeConfig({
  subgraphs: [
    {
      sourceHandler: loadGraphQLHTTPSubgraph("deals", {
        endpoint: "http://deals-svc:8000/graphql",
        useGETForQueries: false,
      }),
    },
    {
      sourceHandler: loadGraphQLHTTPSubgraph("trading", {
        endpoint: "http://trading-svc:8000/graphql",
        useGETForQueries: false,
      }),
    },
  ],
});
```

#### Startup Process

1. **Composition**: `mesh-compose -o supergraph.graphql` 
   - Reads `mesh.config.ts`
   - Fetches schemas from both services  
   - Generates `supergraph.graphql` file

2. **Gateway**: `hive-gateway supergraph`
   - Loads `supergraph.graphql`
   - Starts HTTP server on port 4000
   - Watches for schema changes

#### Docker Deployment

The Dockerfile runs both steps at startup:

```dockerfile
CMD ["sh", "-c", "npx mesh-compose -o supergraph.graphql && npx hive-gateway supergraph"]
```

## Testing

All federation features are tested in `scripts/test_all.py`:

- ✅ Deal entity reference resolution
- ✅ Deal.trades field returns correct trades
- ✅ Status filtering on Deal.trades
- ✅ Empty trades list handling
- ✅ Backward compatibility with existing queries
- ✅ End-to-end workflow with federation

Run tests:
```bash
poetry run python scripts/test_all.py
```

Expected: **17/17 tests passing** including federation validation

## Benefits

1. **Separation of Concerns**: Each service owns its domain data
2. **Flexible Querying**: Clients can fetch related data in a single query
3. **Independent Deployment**: Services can be deployed independently
4. **Type Safety**: Full GraphQL type safety across service boundaries
5. **Performance**: Gateway can optimize queries and cache results
6. **Apollo Federation v2**: Full support for latest federation features
7. **Hot Reload**: Gateway watches supergraph for changes
8. **Modern Stack**: Hive Gateway v2 with active development and support

## Migration from Mesh 0.98.x

If you're upgrading from the previous GraphQL Mesh CLI setup:

1. **Configuration**: `.meshrc.yml` → `mesh.config.ts`
2. **Packages**: Single `@graphql-mesh/cli` → `@graphql-hive/gateway` + `@graphql-mesh/compose-cli`
3. **Process**: Single-step (mesh dev) → Two-step (compose + serve)

See [MIGRATION_SUMMARY.md](./MIGRATION_SUMMARY.md) for complete migration details.

## Troubleshooting

### Gateway won't start

Check logs:
```bash
docker-compose logs gateway
```

Common issues:
- **Composition fails**: Check that both services are running and accessible
- **Supergraph not found**: Ensure mesh-compose runs before hive-gateway
- **Port conflicts**: Verify port 4000 is available

### Deal.trades returns null

Possible causes:
- Trading service not running
- MongoDB doesn't contain trades for the deal
- Federation entity resolution failing

Verify trading service:
```bash
curl http://localhost:4000/graphql -X POST \
  -H "Content-Type: application/json" \
  -d '{"query": "{trades{id dealId amount}}"}'
```

## Resources

- [Hive Gateway Documentation](https://the-guild.dev/graphql/hive/docs/gateway)
- [GraphQL Mesh v1 Migration](https://the-guild.dev/graphql/mesh/v1/migration-from-v0)
- [Apollo Federation v2 Spec](https://www.apollographql.com/docs/federation/)
- [Research Findings](./RESEARCH_FINDINGS.md)
- [Migration Summary](./MIGRATION_SUMMARY.md)

