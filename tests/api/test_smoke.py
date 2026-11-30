"""Smoke test: the stack is up and both services answer. Runs first in any environment."""

import pytest


@pytest.mark.req("REQ-OPS-01")
@pytest.mark.req("REQ-OPS-05")
@pytest.mark.parametrize("service", ["analytics", "store"])
def test_health_reports_ok_with_database_reachable(service, request):
    client = request.getfixturevalue(service)

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


@pytest.mark.req("REQ-API-05")
@pytest.mark.parametrize("service", ["analytics", "store"])
def test_openapi_docs_are_served(service, request):
    client = request.getfixturevalue(service)

    docs = client.get("/docs")
    schema = client.get("/openapi.json")

    assert docs.status_code == 200
    assert schema.status_code == 200
    assert "/health" in schema.json()["paths"]
