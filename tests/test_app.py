from fastapi.testclient import TestClient

from low_and_slow_be.main import app

client = TestClient(app)


def test_openapi_schema_is_served_under_api():
    assert client.get("/api/openapi.json").status_code == 200


def test_docs_are_served_under_api():
    assert client.get("/api/docs").status_code == 200


def test_nothing_is_served_outside_api():
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404
    assert client.get("/redoc").status_code == 404
