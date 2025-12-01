import { defineConfig, type WSTransportOptions } from '@graphql-hive/gateway';

export const gatewayConfig = defineConfig({
  supergraph: './supergraph.graphql',
  port: 4000,
  hostname: '0.0.0.0',
  
  // CORS configuration for cross-origin requests (UI on port 3000, gateway on port 4000)
  cors: {
    origin: '*', // Allow all origins (use '*' instead of boolean)
    credentials: true,
  },
  
  // Enable hot-reload: Gateway watches supergraph file for changes
  // When schema-poller updates the file, gateway automatically reloads
  pollingInterval: 10000, // Check for file changes every 10 seconds (minimum allowed)
  
  // Configure WebSocket transport for subscriptions
  transportEntries: {
    '*.http': {
      options: {
        subscriptions: {
          kind: 'ws',
          options: {
            location: '/graphql', // Strawberry serves WebSocket on same endpoint
          } satisfies WSTransportOptions,
        },
      },
    },
  },
  
  // Configure subgraph endpoints for runtime operations (including subscriptions)
  subgraphs: {
    deals: {
      endpoint: 'http://deals-svc:8000/graphql',
      // WebSocket endpoint for subscriptions
      subscriptionsEndpoint: 'ws://deals-svc:8000/graphql',
    },
    trading: {
      endpoint: 'http://trading-svc:8000/graphql',
      // WebSocket endpoint for subscriptions
      subscriptionsEndpoint: 'ws://trading-svc:8000/graphql',
    },
  },
  
  // Error handling configuration
  maskedErrors: false, // Disable for debugging
  
  // Continue serving requests even if a subgraph is temporarily unavailable
  // The gateway will return partial results or errors for unavailable services
  // while keeping the gateway itself operational
});

