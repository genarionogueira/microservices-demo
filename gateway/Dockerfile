FROM node:20-alpine

WORKDIR /app

# Install system dependencies for multi-process management
RUN apk add --no-cache wget

# Install gateway dependencies
COPY package.json ./
RUN npm install --production

# Copy configuration files
COPY mesh.config.ts ./mesh.config.ts
COPY gateway.config.ts ./gateway.config.ts

# Copy schema poller and startup script
COPY schema-poller.js ./schema-poller.js
COPY start.sh ./start.sh

# Make scripts executable
RUN chmod +x ./start.sh ./schema-poller.js

# Environment variables for configuration
ENV SCHEMA_POLL_INTERVAL=30
ENV SCHEMA_POLL_RETRY_ATTEMPTS=3
ENV COMPOSITION_TIMEOUT=10
ENV REQUIRE_MIN_SERVICES=1

# Health check to verify gateway is serving requests
HEALTHCHECK --interval=10s --timeout=3s --start-period=30s --retries=3 \
  CMD wget --no-verbose --tries=1 --spider http://localhost:4000/graphql || exit 1

EXPOSE 4000

# Use startup script to orchestrate:
# 1. Check service availability
# 2. Generate mesh.config.ts with available services
# 3. Compose initial supergraph
# 4. Start schema poller (background)
# 5. Start Hive Gateway (foreground)
CMD ["./start.sh"]


