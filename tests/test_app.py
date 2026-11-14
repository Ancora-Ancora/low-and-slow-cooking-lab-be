from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient
from routes import all_route_paths

from low_and_slow_be.main import create_app


def test_openapi_schema_is_served_under_api(app_client: TestClient):
    assert app_client.get("/api/openapi.json").status_code == 200


def test_docs_are_served_under_api(app_client: TestClient):
    assert app_client.get("/api/docs").status_code == 200


def test_nothing_is_served_outside_api(app_client: TestClient):
    assert app_client.get("/docs").status_code == 404
    assert app_client.get("/openapi.json").status_code == 404
    assert app_client.get("/redoc").status_code == 404


def test_swagger_oauth2_redirect_stays_under_api(app_client: TestClient):
    assert app_client.get("/docs/oauth2-redirect").status_code == 404
    assert app_client.get("/api/docs/oauth2-redirect").status_code == 200


def test_trailing_slash_redirects_to_the_canonical_path(app_client: TestClient):
    # Kept on purpose (FastAPI's redirect_slashes default): see CLAUDE.md.
    response = app_client.get("/api/health/", follow_redirects=False)
    assert response.status_code == 307
    assert response.headers["location"].endswith("/api/health")


def test_every_route_path_starts_with_api():
    paths = all_route_paths(create_app())
    assert "/api/health" in paths
    assert all(path.startswith("/api") for path in paths), paths


def test_route_walk_sees_hidden_routes_in_nested_routers():
    inner = APIRouter(prefix="/inner")
    inner.add_api_route("/hidden", lambda: None, include_in_schema=False)
    outer = APIRouter(prefix="/outer")
    outer.include_router(inner, prefix="/extra")
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
    app.include_router(outer)

    assert all_route_paths(app) == ["/outer/extra/inner/hidden"]
