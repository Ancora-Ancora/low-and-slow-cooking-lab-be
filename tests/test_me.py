from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from accounts_factory import make_session, make_user
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as DbSession

from low_and_slow_be.core.clock import get_clock

NOW = datetime(2026, 11, 16, 12, 0, tzinfo=UTC)


@pytest.fixture
def me_client(client: TestClient) -> Iterator[TestClient]:
    client.app.dependency_overrides[get_clock] = lambda: lambda: NOW  # type: ignore[attr-defined]
    yield client


def _sign_in(client: TestClient, db: DbSession, *, last_used_at: datetime, **user_kwargs) -> None:
    user = make_user(db, now=NOW, **user_kwargs)
    token = make_session(db, user, last_used_at=last_used_at)
    # The cookie is Secure and the test server is plain http: send it as a header.
    client.headers["Cookie"] = f"lsl_session={token}"


def test_me_without_session_is_401(me_client: TestClient):
    response = me_client.get("/api/me")

    assert response.status_code == 401
    body = response.json()
    assert body["status"] == 401
    assert body["title"] == "Unauthorized"
    assert body["detail"] == "Sign-in required"


def test_health_stays_public(me_client: TestClient):
    assert me_client.get("/api/health").status_code == 200


def test_read_the_current_user(me_client: TestClient, db_session: DbSession):
    _sign_in(me_client, db_session, last_used_at=NOW, language="it")

    response = me_client.get("/api/me")

    assert response.status_code == 200
    assert response.json() == {"display_name": "Matteo", "language": "it", "units": "metric"}


def test_expired_session_is_401(me_client: TestClient, db_session: DbSession):
    _sign_in(me_client, db_session, last_used_at=NOW - timedelta(days=31))

    assert me_client.get("/api/me").status_code == 401


def test_touched_session_resets_the_cookie(me_client: TestClient, db_session: DbSession):
    _sign_in(me_client, db_session, last_used_at=NOW - timedelta(days=29))

    response = me_client.get("/api/me")

    assert response.status_code == 200
    cookie = response.headers["set-cookie"]
    assert cookie.startswith("lsl_session=")
    assert "Max-Age=2592000" in cookie
    assert "HttpOnly" in cookie
    assert "Secure" in cookie
    assert "SameSite=lax" in cookie
    assert "Path=/" in cookie


def test_choose_english(me_client: TestClient, db_session: DbSession):
    _sign_in(me_client, db_session, last_used_at=NOW)

    patched = me_client.patch("/api/me", json={"language": "en"})

    assert patched.status_code == 200
    assert patched.json() == {"display_name": "Matteo", "language": "en", "units": "metric"}
    assert me_client.get("/api/me").json()["language"] == "en"


def test_unsupported_language_is_422(me_client: TestClient, db_session: DbSession):
    _sign_in(me_client, db_session, last_used_at=NOW)

    response = me_client.patch("/api/me", json={"language": "fr"})

    assert response.status_code == 422
    assert ["body", "language"] in [e["loc"] for e in response.json()["errors"]]


def test_units_of_new_user_metric(me_client: TestClient, db_session: DbSession):
    _sign_in(me_client, db_session, last_used_at=NOW)

    assert me_client.get("/api/me").json()["units"] == "metric"


def test_patch_units_keeps_language(me_client: TestClient, db_session: DbSession):
    _sign_in(me_client, db_session, last_used_at=NOW, language="it")

    patched = me_client.patch("/api/me", json={"units": "us"})

    assert patched.status_code == 200
    assert patched.json()["units"] == "us"
    assert patched.json()["language"] == "it"
    later = me_client.get("/api/me").json()
    assert later["units"] == "us"
    assert later["language"] == "it"


def test_patch_unsupported_units(me_client: TestClient, db_session: DbSession):
    _sign_in(me_client, db_session, last_used_at=NOW)

    response = me_client.patch("/api/me", json={"units": "imperial"})

    assert response.status_code == 422
    assert any(e["loc"][-1] == "units" for e in response.json()["errors"])


def test_patch_empty_body_422(me_client: TestClient, db_session: DbSession):
    _sign_in(me_client, db_session, last_used_at=NOW)

    assert me_client.patch("/api/me", json={}).status_code == 422
    assert me_client.patch("/api/me", json={"language": None, "units": None}).status_code == 422


def test_null_language_is_refused(me_client: TestClient, db_session: DbSession):
    _sign_in(me_client, db_session, last_used_at=NOW, language="it")

    response = me_client.patch("/api/me", json={"language": None, "units": "us"})

    assert response.status_code == 422
    assert any(e["loc"][-1] == "language" for e in response.json()["errors"])
    later = me_client.get("/api/me").json()
    assert later["units"] == "metric"
    assert later["language"] == "it"


def test_null_units_is_refused(me_client: TestClient, db_session: DbSession):
    _sign_in(me_client, db_session, last_used_at=NOW)

    response = me_client.patch("/api/me", json={"units": None})

    assert response.status_code == 422
    assert any(e["loc"][-1] == "units" for e in response.json()["errors"])


def test_me_update_schema_is_not_nullable():
    from low_and_slow_be.main import create_app

    properties = create_app().openapi()["components"]["schemas"]["MeUpdate"]["properties"]

    for name in ("language", "units"):
        assert {"type": "null"} not in properties[name].get("anyOf", [])
