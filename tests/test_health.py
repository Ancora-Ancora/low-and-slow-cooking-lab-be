from fastapi.testclient import TestClient

from low_and_slow_be.main import app

client = TestClient(app)


def test_health_returns_ok():
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/json")
    assert r.json() == {"status": "ok"}


def test_health_is_not_served_outside_api():
    assert client.get("/health").status_code == 404
