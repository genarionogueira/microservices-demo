import {
  loadGraphQLHTTPSubgraph,
  defineConfig as defineComposeConfig,
} from "@graphql-mesh/compose-cli";

export const composeConfig = defineComposeConfig({
  subgraphs: [
    {
      sourceHandler: loadGraphQLHTTPSubgraph("deals", {
        endpoint: "http://deals-svc:8000/graphql",
        webSocketEndpoint: "ws://deals-svc:8000/graphql",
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
