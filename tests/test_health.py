from fastapi.testclient import TestClient


def test_health_returns_ok(app_client: TestClient):
    response = app_client.get("/api/health")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert response.json() == {"status": "ok"}


def test_health_is_not_served_outside_api(app_client: TestClient):
    assert app_client.get("/health").status_code == 404
