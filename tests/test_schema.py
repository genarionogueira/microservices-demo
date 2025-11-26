import pytest
from graphql_service.schema import Query, schema


@pytest.mark.asyncio
async def test_hello_query_default():
    """Test hello query with default argument."""
    query = """
    query {
        hello
    }
    """
    result = await schema.execute(query)
    assert result.errors is None
    assert result.data == {"hello": "Hello, World!"}


@pytest.mark.asyncio
async def test_hello_query_with_name():
    """Test hello query with custom name argument."""
    query = """
    query {
        hello(name: "Strawberry")
    }
    """
    result = await schema.execute(query)
    assert result.errors is None
    assert result.data == {"hello": "Hello, Strawberry!"}


@pytest.mark.asyncio
async def test_hello_query_direct():
    """Test hello query directly using Query class."""
    query = Query()
    result = query.hello()
    assert result == "Hello, World!"
    
    result_with_name = query.hello(name="Test")
    assert result_with_name == "Hello, Test!"

