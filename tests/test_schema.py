import pytest
import strawberry

from deals_svc.resolvers import Query, Mutation, Subscription

try:
    # Local development, when src is on PYTHONPATH
    from service.context import GraphQLContext
except ImportError:  # pragma: no cover - runtime fallback for Docker
    from src.service.context import GraphQLContext


schema = strawberry.Schema(
    query=Query,
    mutation=Mutation,
    subscription=Subscription,
)


@pytest.mark.asyncio
async def test_deals_query():
    """Test deals query via GraphQL schema."""
    query = """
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
    """
    result = await schema.execute(query, context_value=GraphQLContext())
    assert result.errors is None
    assert result.data is not None
    assert "deals" in result.data
    assert isinstance(result.data["deals"], list)


@pytest.mark.asyncio
async def test_add_deal_mutation():
    """Test addDeal mutation via GraphQL schema."""
    mutation = """
    mutation {
        addDeal(
            amount: 100000.0
            borrower: "Test Company"
            interestRate: 5.5
            termMonths: 36
        ) {
            id
            amount
            borrower
            status
            interestRate
            termMonths
        }
    }
    """
    result = await schema.execute(mutation, context_value=GraphQLContext())
    assert result.errors is None
    assert result.data is not None
    assert "addDeal" in result.data
    deal = result.data["addDeal"]
    assert deal["amount"] == 100000.0
    assert deal["borrower"] == "Test Company"
    assert deal["status"] == "pending"
    assert deal["interestRate"] == 5.5
    assert deal["termMonths"] == 36
    assert "id" in deal


@pytest.mark.asyncio
async def test_delete_deal_mutation():
    """Test deleteDeal mutation via GraphQL schema."""
    # First, add a deal to delete
    mutation_add = """
    mutation {
        addDeal(
            amount: 50000.0
            borrower: "Delete Test Company"
            interestRate: 6.0
            termMonths: 24
        ) {
            id
        }
    }
    """
    result_add = await schema.execute(mutation_add, context_value=GraphQLContext())
    assert result_add.errors is None
    assert result_add.data is not None
    deal_id = result_add.data["addDeal"]["id"]

    # Now delete it
    mutation_delete = f"""
    mutation {{
        deleteDeal(id: "{deal_id}")
    }}
    """
    result_delete = await schema.execute(mutation_delete, context_value=GraphQLContext())
    assert result_delete.errors is None
    assert result_delete.data is not None
    assert "deleteDeal" in result_delete.data
    assert result_delete.data["deleteDeal"] is True
