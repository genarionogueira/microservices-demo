# GraphQL Strawberry Hello World

A minimal GraphQL microservice using Strawberry GraphQL with FastAPI, Poetry for dependency management, and Docker containerization.

## Features

- GraphQL API with Strawberry
- FastAPI as ASGI server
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
poetry run uvicorn src.graphql_service.main:app --reload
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
docker build -t graphql-hello-world .
docker run -p 8000:8000 graphql-hello-world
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

## GraphQL Query Examples

### Simple Hello Query
```graphql
query {
  hello
}
```

Response:
```json
{
  "data": {
    "hello": "Hello, World!"
  }
}
```

### Hello Query with Custom Name
```graphql
query {
  hello(name: "Strawberry")
}
```

Response:
```json
{
  "data": {
    "hello": "Hello, Strawberry!"
  }
}
```

## Project Structure

```
microservices-arc/
├── src/
│   └── graphql_service/
│       ├── __init__.py
│       ├── main.py              # FastAPI app with Strawberry GraphQL
│       └── schema.py            # GraphQL schema definition
├── tests/
│   ├── __init__.py
│   └── test_schema.py           # Unit tests for GraphQL queries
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
- `poetry run uvicorn src.graphql_service.main:app --reload` - Run development server
- `poetry shell` - Activate virtual environment

## Endpoints

- `POST /graphql` - GraphQL endpoint
- `GET /graphql` - GraphQL playground/IDE
- `GET /health` - Health check endpoint

## License

MIT

