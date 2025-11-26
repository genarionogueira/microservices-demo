import { defineConfig, type WSTransportOptions } from '@graphql-hive/gateway';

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
    },
  },
  maskedErrors: false, // Disable for debugging
});

