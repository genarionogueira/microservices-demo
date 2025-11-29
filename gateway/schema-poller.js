#!/usr/bin/env node

/**
 * Schema Poller Service
 * 
 * Monitors subgraph GraphQL endpoints for schema changes and triggers
 * automatic recomposition of the supergraph when changes are detected.
 * 
 * Features:
 * - Polls subgraphs at configurable intervals
 * - Detects schema changes via introspection and hashing
 * - Handles unavailable services gracefully
 * - Atomic file updates to prevent race conditions
 * - Automatic retry with exponential backoff
 */

import { exec } from 'child_process';
import { promisify } from 'util';
import { createHash } from 'crypto';
import { readFile, writeFile, rename, unlink } from 'fs/promises';
import { existsSync } from 'fs';
import { dirname } from 'path';

const execAsync = promisify(exec);

// Configuration from environment variables
const POLL_INTERVAL = parseInt(process.env.SCHEMA_POLL_INTERVAL || '30', 10) * 1000; // Default: 30 seconds
const RETRY_ATTEMPTS = parseInt(process.env.SCHEMA_POLL_RETRY_ATTEMPTS || '3', 10);
const COMPOSITION_TIMEOUT = parseInt(process.env.COMPOSITION_TIMEOUT || '10', 10) * 1000; // Default: 10 seconds
const REQUIRE_MIN_SERVICES = parseInt(process.env.REQUIRE_MIN_SERVICES || '1', 10);

// Subgraph configuration
const SUBGRAPHS = [
  {
    name: 'deals',
    endpoint: process.env.DEALS_ENDPOINT || 'http://deals-svc:8000/graphql',
  },
  {
    name: 'trading',
    endpoint: process.env.TRADING_ENDPOINT || 'http://trading-svc:8000/graphql',
  },
];

// Schema cache: stores hash of each subgraph's schema
const schemaCache = new Map();

// Service availability tracking
const serviceAvailability = new Map();

/**
 * Introspection query to fetch schema SDL
 */
const INTROSPECTION_QUERY = `
  query IntrospectionQuery {
    __schema {
      queryType { name }
      mutationType { name }
      subscriptionType { name }
      types {
        ...FullType
      }
      directives {
        name
        description
        locations
        args {
          ...InputValue
        }
      }
    }
  }

  fragment FullType on __Type {
    kind
    name
    description
    fields(includeDeprecated: true) {
      name
      description
      args {
        ...InputValue
      }
      type {
        ...TypeRef
      }
      isDeprecated
      deprecationReason
    }
    inputFields {
      ...InputValue
    }
    interfaces {
      ...TypeRef
    }
    enumValues(includeDeprecated: true) {
      name
      description
      isDeprecated
      deprecationReason
    }
    possibleTypes {
      ...TypeRef
    }
  }

  fragment InputValue on __InputValue {
    name
    description
    type { ...TypeRef }
    defaultValue
  }

  fragment TypeRef on __Type {
    kind
    name
    ofType {
      kind
      name
      ofType {
        kind
        name
        ofType {
          kind
          name
          ofType {
            kind
            name
            ofType {
              kind
              name
              ofType {
                kind
                name
                ofType {
                  kind
                  name
                }
              }
            }
          }
        }
      }
    }
  }
`;

/**
 * Hash a schema string to detect changes
 */
function hashSchema(schema) {
  return createHash('sha256').update(JSON.stringify(schema)).digest('hex');
}

/**
 * Fetch schema from a subgraph with retry logic
 */
async function fetchSubgraphSchema(subgraph, attempt = 1) {
  try {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 5000); // 5 second timeout per request

    const response = await fetch(subgraph.endpoint, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ query: INTROSPECTION_QUERY }),
      signal: controller.signal,
    });

    clearTimeout(timeout);

    if (!response.ok) {
      throw new Error(`HTTP ${response.status}: ${response.statusText}`);
    }

    const result = await response.json();

    if (result.errors) {
      throw new Error(`GraphQL errors: ${JSON.stringify(result.errors)}`);
    }

    return result.data;
  } catch (error) {
    if (attempt < RETRY_ATTEMPTS) {
      const delay = Math.pow(2, attempt) * 1000; // Exponential backoff
      console.log(`[${subgraph.name}] Retry attempt ${attempt}/${RETRY_ATTEMPTS} after ${delay}ms...`);
      await new Promise(resolve => setTimeout(resolve, delay));
      return fetchSubgraphSchema(subgraph, attempt + 1);
    }
    throw error;
  }
}

/**
 * Check if a subgraph is available and fetch its schema
 */
async function checkSubgraph(subgraph) {
  try {
    const schema = await fetchSubgraphSchema(subgraph);
    const hash = hashSchema(schema);
    
    const previousHash = schemaCache.get(subgraph.name);
    const wasAvailable = serviceAvailability.get(subgraph.name);
    
    // Update availability
    serviceAvailability.set(subgraph.name, true);
    
    // Check if schema changed
    const schemaChanged = previousHash && previousHash !== hash;
    const serviceRecovered = !wasAvailable && wasAvailable !== undefined;
    
    // Update cache
    schemaCache.set(subgraph.name, hash);
    
    if (serviceRecovered) {
      console.log(`[${subgraph.name}] ✓ Service came back online`);
    }
    
    return {
      name: subgraph.name,
      available: true,
      changed: schemaChanged,
      recovered: serviceRecovered,
      hash,
    };
  } catch (error) {
    const wasAvailable = serviceAvailability.get(subgraph.name);
    serviceAvailability.set(subgraph.name, false);
    
    if (wasAvailable || wasAvailable === undefined) {
      console.warn(`[${subgraph.name}] ✗ Service unavailable: ${error.message}`);
    }
    
    return {
      name: subgraph.name,
      available: false,
      changed: false,
      recovered: false,
      error: error.message,
    };
  }
}

/**
 * Generate dynamic mesh.config.ts with only available services
 */
async function generateMeshConfig(availableSubgraphs) {
  const subgraphConfigs = availableSubgraphs.map(sg => {
    const config = SUBGRAPHS.find(s => s.name === sg.name);
    const webSocketEndpoint = config.endpoint.replace('http://', 'ws://');
    
    return `    {
      sourceHandler: loadGraphQLHTTPSubgraph("${sg.name}", {
        endpoint: "${config.endpoint}",
        webSocketEndpoint: "${webSocketEndpoint}",
        useGETForQueries: false,
      }),
    }`;
  }).join(',\n');

  const configContent = `import {
  loadGraphQLHTTPSubgraph,
  defineConfig as defineComposeConfig,
} from "@graphql-mesh/compose-cli";

// Auto-generated by schema-poller.js at ${new Date().toISOString()}
// Available services: ${availableSubgraphs.map(s => s.name).join(', ')}

export const composeConfig = defineComposeConfig({
  subgraphs: [
${subgraphConfigs}
  ],
});
`;

  // Write to temporary file first
  const tempFile = './mesh.config.ts.tmp';
  await writeFile(tempFile, configContent, 'utf8');
  
  // Atomic rename
  await rename(tempFile, './mesh.config.ts');
  
  console.log(`[config] Generated mesh.config.ts with ${availableSubgraphs.length} service(s)`);
}

/**
 * Compose supergraph from current mesh.config.ts
 */
async function composeSupergraph() {
  try {
    console.log('[compose] Starting supergraph composition...');
    
    const { stdout, stderr } = await execAsync(
      'npx mesh-compose -o supergraph.graphql.tmp',
      { timeout: COMPOSITION_TIMEOUT }
    );
    
    if (stderr && !stderr.includes('success')) {
      console.warn('[compose] Composition warnings:', stderr);
    }
    
    // Validate that the file was created and is not empty
    if (!existsSync('./supergraph.graphql.tmp')) {
      throw new Error('Composition did not produce output file');
    }
    
    const content = await readFile('./supergraph.graphql.tmp', 'utf8');
    if (content.trim().length === 0) {
      throw new Error('Composed supergraph is empty');
    }
    
    // Atomic rename - this triggers the gateway's file watcher
    await rename('./supergraph.graphql.tmp', './supergraph.graphql');
    
    console.log('[compose] ✓ Supergraph composed successfully');
    console.log('[compose] Gateway will hot-reload the new schema');
    
    return true;
  } catch (error) {
    console.error('[compose] ✗ Composition failed:', error.message);
    
    // Clean up temp file if it exists
    try {
      if (existsSync('./supergraph.graphql.tmp')) {
        await unlink('./supergraph.graphql.tmp');
      }
    } catch (cleanupError) {
      // Ignore cleanup errors
    }
    
    return false;
  }
}

/**
 * Main polling loop
 */
async function pollSubgraphs() {
  console.log('[poller] Checking subgraphs for schema changes...');
  
  // Check all subgraphs in parallel
  const results = await Promise.all(
    SUBGRAPHS.map(sg => checkSubgraph(sg))
  );
  
  const available = results.filter(r => r.available);
  const unavailable = results.filter(r => !r.available);
  const changed = results.filter(r => r.changed || r.recovered);
  
  console.log(`[poller] Status: ${available.length} available, ${unavailable.length} unavailable`);
  
  // Check minimum services requirement
  if (available.length < REQUIRE_MIN_SERVICES) {
    console.warn(`[poller] ⚠ Only ${available.length} service(s) available (minimum: ${REQUIRE_MIN_SERVICES})`);
    console.warn('[poller] Skipping composition until more services are available');
    return;
  }
  
  // If any schema changed or service recovered, recompose
  if (changed.length > 0) {
    const changeReasons = changed.map(c => {
      if (c.recovered) return `${c.name} (recovered)`;
      if (c.changed) return `${c.name} (schema changed)`;
      return c.name;
    });
    
    console.log(`[poller] 🔄 Schema changes detected: ${changeReasons.join(', ')}`);
    
    // Generate new config with available services
    await generateMeshConfig(available);
    
    // Recompose supergraph
    const success = await composeSupergraph();
    
    if (success) {
      console.log('[poller] ✓ Schema update completed successfully');
    } else {
      console.error('[poller] ✗ Schema update failed - keeping previous schema');
    }
  } else {
    console.log('[poller] No changes detected');
  }
}

/**
 * Initialize poller
 */
async function initialize() {
  console.log('========================================');
  console.log('Schema Poller Service');
  console.log('========================================');
  console.log(`Poll interval: ${POLL_INTERVAL / 1000}s`);
  console.log(`Retry attempts: ${RETRY_ATTEMPTS}`);
  console.log(`Composition timeout: ${COMPOSITION_TIMEOUT / 1000}s`);
  console.log(`Minimum services: ${REQUIRE_MIN_SERVICES}`);
  console.log('Monitored subgraphs:');
  SUBGRAPHS.forEach(sg => {
    console.log(`  - ${sg.name}: ${sg.endpoint}`);
  });
  console.log('========================================\n');
  
  // Initial poll to populate cache
  console.log('[init] Performing initial schema check...');
  await pollSubgraphs();
  
  // Start polling loop
  setInterval(async () => {
    try {
      await pollSubgraphs();
    } catch (error) {
      console.error('[poller] Unexpected error:', error);
    }
  }, POLL_INTERVAL);
  
  console.log(`[init] ✓ Poller started (polling every ${POLL_INTERVAL / 1000}s)\n`);
}

// Handle graceful shutdown
process.on('SIGTERM', () => {
  console.log('[poller] Received SIGTERM, shutting down gracefully...');
  process.exit(0);
});

process.on('SIGINT', () => {
  console.log('[poller] Received SIGINT, shutting down gracefully...');
  process.exit(0);
});

// Start the poller
initialize().catch(error => {
  console.error('[poller] Failed to initialize:', error);
  process.exit(1);
});

