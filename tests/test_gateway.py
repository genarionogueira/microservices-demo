import os


def test_gateway_mesh_config_exists_and_has_expected_endpoints():
    """
    Ensure the Mesh gateway configuration exists and points to the expected
    in-cluster service URLs for deals and trading.
    """
    project_root = os.path.dirname(os.path.dirname(__file__))
    mesh_config_path = os.path.join(project_root, "gateway", ".meshrc.yml")

    assert os.path.exists(mesh_config_path), "gateway/.meshrc.yml should exist"

    with open(mesh_config_path, "r", encoding="utf-8") as f:
        contents = f.read()

    assert "http://deals-svc:8000/graphql" in contents
    assert "http://trading-svc:8000/graphql" in contents


def test_gateway_mesh_config_has_redis_cache():
    """
    Ensure the Mesh gateway configuration uses Redis for caching
    to avoid browser-only localforage cache issues.
    """
    project_root = os.path.dirname(os.path.dirname(__file__))
    mesh_config_path = os.path.join(project_root, "gateway", ".meshrc.yml")

    assert os.path.exists(mesh_config_path), "gateway/.meshrc.yml should exist"

    with open(mesh_config_path, "r", encoding="utf-8") as f:
        contents = f.read()

    # Verify Redis cache configuration is present
    assert "cache:" in contents, "Mesh config should have cache section"
    assert "redis:" in contents, "Mesh config should use Redis cache"
    assert "host: redis" in contents, "Redis cache should point to redis host"
    assert "port: 6379" in contents, "Redis cache should use port 6379"


def test_gateway_package_json_has_redis_cache_dependency():
    """
    Ensure the gateway package.json includes the Redis cache handler dependency.
    """
    project_root = os.path.dirname(os.path.dirname(__file__))
    package_json_path = os.path.join(project_root, "gateway", "package.json")

    assert os.path.exists(package_json_path), "gateway/package.json should exist"

    with open(package_json_path, "r", encoding="utf-8") as f:
        contents = f.read()

    assert "@graphql-mesh/cache-redis" in contents, \
        "package.json should include @graphql-mesh/cache-redis dependency"


