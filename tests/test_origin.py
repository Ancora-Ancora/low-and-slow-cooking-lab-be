import pytest
from fastapi.testclient import TestClient

from low_and_slow_be.main import create_app

PROBLEM_JSON = "application/problem+json"
FOREIGN = {"Origin": "https://evil.example"}


@pytest.fixture
def client():
    app = create_app()

    @app.post("/api/_probe")
    def probe():
        return {"ok": True}

    return TestClient(app)


def test_foreign_origin_is_refused(client):
    response = client.post("/api/_probe", headers=FOREIGN)
    assert response.status_code == 403
    assert response.headers["content-type"] == PROBLEM_JSON
    body = response.json()
    assert body["title"] == "Forbidden"
    assert body["status"] == 403


def test_own_origin_passes(client):
    response = client.post("/api/_probe", headers={"Origin": "http://localhost:5173"})
    assert response.status_code == 200


def test_missing_origin_passes(client):
    assert client.post("/api/_probe").status_code == 200


def test_safe_methods_are_not_checked(client):
    assert client.get("/api/health", headers=FOREIGN).status_code == 200


def test_paths_outside_api_are_not_checked(client):
    assert client.post("/other", headers=FOREIGN).status_code != 403
