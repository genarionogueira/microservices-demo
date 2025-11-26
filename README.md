# Microservices Trading Platform

A minimalist trading platform with microservices architecture using Strawberry GraphQL with FastAPI and Apollo Federation. The platform consists of multiple services that work together through a federated GraphQL gateway.

## Services

- **Deals Service** - Manages deal origination and lifecycle
- **Trading Service** - Handles trade execution and fills
- **Gateway** - GraphQL Mesh gateway that federates all services

## Features

- **GraphQL Federation** - Services extend each other's types across service boundaries
- GraphQL API with Strawberry
- FastAPI as ASGI server
- Automatic deal origination (randomly generates deals every 5 seconds)
- Automatic trade generation for new deals
- Real-time deal updates via GraphQL subscriptions
- MongoDB for data persistence
- Redis for event streaming and caching
- Poetry for dependency management
- Docker containerization
- Comprehensive unit tests with pytest

## Prerequisites

- Python 3.11+
- Poetry (install from [poetry.eustace.io](https://python-poetry.org/docs/#installation))
- Docker and Docker Compose (optional, for containerized deployment)

## Setup

### Using Poetry (Recommended)

1. Install dependencies:
```bash
poetry install
```

2. Activate the virtual environment:
```bash
poetry shell
```

3. Run the development server:
```bash
poetry run uvicorn src.deals_svc.main:app --reload
```

The service will be available at:
- GraphQL endpoint: `http://localhost:8000/graphql`
- GraphQL Playground: `http://localhost:8000/graphql` (GET request)
- Health check: `http://localhost:8000/health`

### Using Docker

1. Build and run with Docker Compose:
```bash
docker-compose up --build
```

2. Or build and run with Docker directly:
```bash
docker build -t deals-service .
docker run -p 8000:8000 deals-service
```

### Gateway (GraphQL Mesh)

When you run the stack with Docker Compose, a GraphQL Mesh gateway container is also started to provide a single unified GraphQL endpoint across services.

- Unified GraphQL endpoint (gateway): `http://localhost:4000/graphql`
- Deals service (direct): `http://localhost:8000/graphql`
- Trading service (direct): `http://localhost:8001/graphql`

The gateway composes the schemas of:

- `deals-svc` at `http://deals-svc:8000/graphql`
- `trading-svc` at `http://trading-svc:8000/graphql`

For this prototype, the gateway uses schema introspection via GraphQL Mesh to fetch and merge the schemas from each service at startup.

## Testing

Run tests using Poetry:
```bash
poetry run pytest
```

Or with verbose output:
```bash
poetry run pytest -v
```

## GraphQL Operations

### Query: Get All Deals

```graphql
query {
  deals {
    id
    amount
    borrower
    status
    interestRate
    termMonths
    createdAt
    updatedAt
  }
}
```

Response:
```json
{
  "data": {
    "deals": [
      {
        "id": "507f1f77bcf86cd799439011",
        "amount": 250000.0,
        "borrower": "Acme Corporation",
        "status": "pending",
        "interestRate": 5.5,
        "termMonths": 36,
        "createdAt": "2024-01-15T10:30:00Z",
        "updatedAt": "2024-01-15T10:30:00Z"
      }
    ]
  }
}
```

### Mutation: Add a Deal

```graphql
mutation {
  addDeal(
    amount: 500000.0
    borrower: "TechStart Inc"
    interestRate: 6.5
    termMonths: 48
  ) {
    id
    amount
    borrower
    status
    interestRate
    termMonths
  }
}
```

Response:
```json
{
  "data": {
    "addDeal": {
      "id": "507f1f77bcf86cd799439012",
      "amount": 500000.0,
      "borrower": "TechStart Inc",
      "status": "pending",
      "interestRate": 6.5,
      "termMonths": 48
    }
  }
}
```

### Mutation: Delete a Deal

```graphql
mutation {
  deleteDeal(id: "507f1f77bcf86cd799439011")
}
```

Response:
```json
{
  "data": {
    "deleteDeal": true
  }
}
```

### Subscription: Deal Updates

```graphql
subscription {
  dealUpdates {
    eventType
    deal {
      id
      amount
      borrower
      status
      interestRate
      termMonths
      createdAt
      updatedAt
    }
  }
}
```

This subscription will receive real-time updates whenever deals are added, updated, or deleted. Event types include:
- `ADD` - New deal created
- `UPDATE` - Deal updated (future feature)
- `DELETE` - Deal deleted

You can also request **replay** of past events using the optional `fromId` argument, which follows Redis Stream ID semantics (events with IDs strictly greater than `fromId` will be delivered):

```graphql
subscription {
  dealUpdates(fromId: "1700000000000-0") {
    eventType
    deal {
      id
      amount
      borrower
      status
      interestRate
      termMonths
      createdAt
      updatedAt
    }
  }
}
```

## Federation: Query Deals with Trades

The platform uses **Apollo Federation** to allow the trading service to extend Deal entities. You can query deals and their associated trades in a single federated query through the gateway:

```graphql
query {
  deals {
    id
    amount
    borrower
    status
    # Extended field from trading-svc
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

You can also filter trades by status:

```graphql
query {
  deals {
    id
    amount
    borrower
    # Only get filled trades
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

For more details on federation features, see [FEDERATION_GUIDE.md](FEDERATION_GUIDE.md).

## Origination Service

The service automatically generates random deals every 5 seconds with:
- Random amounts between $10,000 and $1,000,000
- Random borrower names from a predefined list
- Random interest rates between 3.0% and 12.0%
- Random loan terms: 12, 24, 36, 48, or 60 months
- Status: "pending" (for all new deals)

## Project Structure

```
microservices-arc/
├── src/
│   └── deals_svc/
│       ├── __init__.py
│       ├── main.py              # FastAPI app with Strawberry GraphQL
│       ├── schema.py             # GraphQL schema definition
│       ├── mongodb_client.py    # MongoDB operations
│       ├── redis_client.py      # Redis operations
│       ├── heartbeat.py         # Heartbeat service
│       └── origination.py        # Deal origination service
├── tests/
│   ├── __init__.py
│   └── test_schema.py           # Unit tests for GraphQL operations
├── pyproject.toml               # Poetry configuration and dependencies
├── Dockerfile                   # Container definition
├── docker-compose.yml           # Docker Compose configuration
└── README.md                    # This file
```

## Poetry Commands

- `poetry install` - Install dependencies
- `poetry add <package>` - Add new dependency
- `poetry add --group dev <package>` - Add dev dependency
- `poetry run pytest` - Run tests
- `poetry run uvicorn src.deals_svc.main:app --reload` - Run development server
- `poetry shell` - Activate virtual environment

## Endpoints

- `POST /graphql` - GraphQL endpoint
- `GET /graphql` - GraphQL playground/IDE
- `GET /health` - Health check endpoint (includes Redis, MongoDB, and origination service status)

## License

MIT
