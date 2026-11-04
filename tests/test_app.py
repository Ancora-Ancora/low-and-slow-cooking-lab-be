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


def test_swagger_oauth2_redirect_stays_under_api():
    assert client.get("/docs/oauth2-redirect").status_code == 404
    assert client.get("/api/docs/oauth2-redirect").status_code == 200


def test_every_route_path_starts_with_api():
    # Included routers are wrapped without a `path` attribute in recent FastAPI,
    # so cover them through the generated OpenAPI paths as well.
    plain = [p for p in (getattr(r, "path", None) for r in app.routes) if p]
    documented = list(app.openapi()["paths"])
    assert "/api/health" in documented
    assert all(p.startswith("/api") for p in plain + documented), (plain, documented)
