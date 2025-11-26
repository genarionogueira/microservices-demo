# Deals Origination Service

A minimalist trading platform deals service using Strawberry GraphQL with FastAPI. This service randomly generates deals (potential loans) and provides GraphQL operations for querying, mutating, and subscribing to deal updates.

## Features

- GraphQL API with Strawberry
- FastAPI as ASGI server
- Automatic deal origination (randomly generates deals every 5 seconds)
- Real-time deal updates via GraphQL subscriptions
- MongoDB for deal persistence
- Redis for event streaming
- Poetry for dependency management
- Docker containerization
- Unit tests with pytest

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
