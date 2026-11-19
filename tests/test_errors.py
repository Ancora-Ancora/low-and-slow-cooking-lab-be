import logging

import anyio
import pytest
from fastapi import APIRouter, HTTPException
from fastapi.testclient import TestClient
from pydantic import BaseModel
from starlette.responses import StreamingResponse

from low_and_slow_be.core.errors import Conflict, ExistingRef, Forbidden, NotFound, Unauthorized
from low_and_slow_be.core.logging import RequestIdFilter
from low_and_slow_be.main import create_app

PROBLEM_JSON = "application/problem+json"


class Item(BaseModel):
    name: str


def build_test_router() -> APIRouter:
    router = APIRouter(prefix="/_test")

    @router.get("/not-found")
    def not_found():
        raise NotFound("Recipe 42 not found")

    @router.get("/conflict")
    def conflict():
        raise Conflict("Recipe name already used")

    @router.get("/conflict-existing")
    def conflict_existing():
        raise Conflict("Cut already exists", existing=ExistingRef(kind="cut", id="beef-italian-7"))

    @router.get("/unauthorized")
    def unauthorized():
        raise Unauthorized("Sign-in required")

    @router.get("/forbidden")
    def forbidden():
        raise Forbidden("Not yours")

    @router.post("/items")
    def items(item: Item, limit: int):
        return {"name": item.name, "limit": limit}

    @router.get("/boom")
    def boom():
        raise RuntimeError("secret internals")

    @router.get("/http/{status}")
    def http_status(status: int):
        details = {
            503: "db down",
            500: "secret internals",
            599: "odd status",
            400: {"a": 1},
        }
        raise HTTPException(status, details[status])

    @router.get("/stream-boom")
    def stream_boom():
        def chunks():
            yield b"first"
            raise RuntimeError("mid-stream failure")

        return StreamingResponse(chunks())

    return router


def make_app():
    app = create_app()
    router = APIRouter(prefix="/api")
    router.include_router(build_test_router())
    app.include_router(router)
    return app


@pytest.fixture
def app():
    # create_app() reconfigures logging, so it must run before `logged`.
    return make_app()


@pytest.fixture
def client(app):
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def logged(app, caplog):
    caplog.handler.addFilter(RequestIdFilter())
    with caplog.at_level(logging.ERROR):
        yield caplog


def test_unknown_api_route_is_problem_details(client):
    response = client.get("/api/does-not-exist")
    assert response.status_code == 404
    assert response.headers["content-type"] == PROBLEM_JSON
    body = response.json()
    assert body["type"] == "about:blank"
    assert body["title"] == "Not Found"
    assert body["status"] == 404


def test_method_not_allowed_is_problem_details(client):
    response = client.post("/api/health")
    assert response.status_code == 405
    assert response.json()["status"] == 405
    assert response.headers["content-type"] == PROBLEM_JSON
    assert "GET" in response.headers["Allow"]


def test_validation_error_lists_fields(client):
    response = client.post("/api/_test/items?limit=x", json={})
    assert response.status_code == 422
    assert response.headers["content-type"] == PROBLEM_JSON
    body = response.json()
    assert body["status"] == 422
    errors = {tuple(e["loc"]): e for e in body["errors"]}
    assert ("body", "name") in errors
    assert ("query", "limit") in errors
    for error in errors.values():
        assert set(error) == {"loc", "msg", "type"}


def test_invalid_path_parameter_lists_the_field(client):
    response = client.get("/api/_test/http/not-a-number")
    assert response.status_code == 422
    assert response.headers["content-type"] == PROBLEM_JSON
    body = response.json()
    assert body["status"] == 422
    errors = {tuple(e["loc"]): e for e in body["errors"]}
    assert ("path", "status") in errors
    assert set(errors[("path", "status")]) == {"loc", "msg", "type"}


def test_not_found_maps_to_404(client):
    response = client.get("/api/_test/not-found")
    assert response.status_code == 404
    assert response.json()["detail"] == "Recipe 42 not found"


def test_conflict_maps_to_409(client):
    response = client.get("/api/_test/conflict")
    assert response.status_code == 409
    assert response.json() == {
        "type": "about:blank",
        "title": "Conflict",
        "status": 409,
        "detail": "Recipe name already used",
    }


def test_conflict_names_the_existing_row(client):
    response = client.get("/api/_test/conflict-existing")
    assert response.status_code == 409
    assert response.headers["content-type"] == PROBLEM_JSON
    body = response.json()
    assert body["detail"] == "Cut already exists"
    assert body["existing"] == {"kind": "cut", "id": "beef-italian-7"}


def test_unauthorized_maps_to_401(client):
    response = client.get("/api/_test/unauthorized")
    assert response.status_code == 401
    assert response.json()["detail"] == "Sign-in required"


def test_forbidden_maps_to_403(client):
    response = client.get("/api/_test/forbidden")
    assert response.status_code == 403
    assert response.json()["detail"] == "Not yours"


def test_unexpected_failure_is_500_without_internals(client):
    response = client.get("/api/_test/boom")
    assert response.status_code == 500
    assert response.status_code not in {502, 503, 504}
    assert response.headers["content-type"] == PROBLEM_JSON
    body = response.json()
    assert body["status"] == 500
    assert "detail" not in body
    assert "secret internals" not in response.text
    assert "Traceback" not in response.text
    assert response.headers["X-Request-ID"]


def test_unexpected_failure_is_logged_with_request_id(client, logged):
    client.get("/api/_test/boom", headers={"X-Request-ID": "abc-123"})
    records = [r for r in logged.records if r.levelno == logging.ERROR and r.exc_info]
    assert records
    assert records[0].request_id == "abc-123"
    assert "secret internals" in logged.text
    assert "Traceback" in logged.text


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/api/does-not-exist"),
        ("post", "/api/health"),
        ("get", "/api/_test/conflict"),
        ("post", "/api/_test/items"),
        ("get", "/api/_test/boom"),
    ],
)
def test_error_responses_have_request_id(client, method, path):
    response = getattr(client, method)(path, headers={"X-Request-ID": "rid-1"})
    assert response.status_code >= 400
    assert response.headers["X-Request-ID"] == "rid-1"


def test_failure_after_response_start_is_reraised(app, logged):
    sent = []

    async def receive():
        # The body is empty; afterwards the client stays connected forever.
        await anyio.sleep_forever()

    async def send(message):
        sent.append(message)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "path": "/api/_test/stream-boom",
        "raw_path": b"/api/_test/stream-boom",
        "query_string": b"",
        "root_path": "",
        "scheme": "http",
        "headers": [(b"x-request-id", b"stream-1")],
        "server": ("testserver", 80),
        "client": ("testclient", 1),
    }

    async def run():
        await app(scope, receive, send)

    with pytest.raises(BaseException, match="mid-stream failure"):
        anyio.run(run)

    starts = [m for m in sent if m["type"] == "http.response.start"]
    assert len(starts) == 1
    assert starts[0]["status"] == 200
    records = [r for r in logged.records if r.levelno == logging.ERROR and r.exc_info]
    assert records
    assert records[0].request_id == "stream-1"


@pytest.mark.parametrize(
    "status, leaked", [(503, "db down"), (500, "secret internals"), (599, "odd")]
)
def test_http_exception_5xx_becomes_a_bare_500(client, status, leaked):
    response = client.get(f"/api/_test/http/{status}")
    assert response.status_code == 500
    assert response.headers["content-type"] == PROBLEM_JSON
    body = response.json()
    assert body["status"] == 500
    assert body["title"] == "Internal Server Error"
    assert "detail" not in body
    assert leaked not in response.text


def test_http_exception_non_string_detail_is_coerced(client):
    response = client.get("/api/_test/http/400")
    assert response.status_code == 400
    assert isinstance(response.json()["detail"], str)
