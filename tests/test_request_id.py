import re

import pytest
from fastapi.testclient import TestClient

from low_and_slow_be.main import create_app


@pytest.fixture
def client():
    return TestClient(create_app())


def test_valid_id_is_echoed(client):
    response = client.get("/api/health", headers={"X-Request-ID": "abc-123"})
    assert response.headers["X-Request-ID"] == "abc-123"


def test_missing_id_is_generated_and_unique(client):
    first = client.get("/api/health").headers["X-Request-ID"]
    second = client.get("/api/health").headers["X-Request-ID"]
    assert first
    assert second
    assert first != second


@pytest.mark.parametrize("sent", ["a" * 129, "abc 123", "abc/123", ""])
def test_invalid_id_is_replaced(client, sent):
    response = client.get("/api/health", headers={"X-Request-ID": sent})
    received = response.headers["X-Request-ID"]
    assert received != sent
    assert re.fullmatch(r"[0-9a-f]{32}", received)


def test_unknown_route_still_has_request_id(client):
    response = client.get("/api/does-not-exist")
    assert response.status_code == 404
    assert response.headers["X-Request-ID"]
