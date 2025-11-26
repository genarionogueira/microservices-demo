FROM node:20-alpine

WORKDIR /app

# Install gateway dependencies
COPY package.json ./
RUN npm install --production

# Copy Mesh v1 configuration (TypeScript)
COPY mesh.config.ts ./mesh.config.ts
COPY gateway.config.ts ./gateway.config.ts

EXPOSE 4000

# Compose supergraph from mesh.config.ts, then start Hive Gateway v2
CMD ["sh", "-c", "npx mesh-compose -o supergraph.graphql && npx hive-gateway supergraph"]


