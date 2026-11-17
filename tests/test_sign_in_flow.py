from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx2
import pytest
from accounts_factory import make_user
from fastapi.testclient import TestClient
from oidc_provider import authorize, sign_in
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from low_and_slow_be.accounts import service
from low_and_slow_be.accounts.models import Session, SignInAttempt, User
from low_and_slow_be.core.clock import get_clock
from low_and_slow_be.core.config import Settings, get_settings

FAILED = "/welcome?signin=failed"


class MovableClock:
    def __init__(self) -> None:
        self.now = datetime.now(UTC)

    def __call__(self) -> datetime:
        return self.now


def _set_cookies(response: httpx2.Response) -> dict[str, str]:
    """Name -> full `Set-Cookie` header of each cookie the response sets."""
    return {h.split("=", 1)[0]: h for h in response.headers.get_list("set-cookie")}


def _sessions(db: DbSession) -> list[Session]:
    return list(db.scalars(select(Session)))


def _attempts(db: DbSession) -> list[SignInAttempt]:
    return list(db.scalars(select(SignInAttempt)))


def _user(db: DbSession, issuer: str, subject: str = "matteo") -> User:
    return db.scalars(select(User).where(User.issuer == issuer, User.subject == subject)).one()


def _assert_failed(response: httpx2.Response, db: DbSession, *, attempt_loaded=True) -> None:
    assert response.status_code == 302
    assert response.headers["location"] == FAILED
    cookies = _set_cookies(response)
    assert "lsl_session" not in cookies
    assert "Max-Age=0" in cookies["lsl_signin"] or 'lsl_signin=""' in cookies["lsl_signin"]
    assert _sessions(db) == []
    if attempt_loaded:
        # Once loaded, the attempt is gone whatever the outcome (single use).
        assert _attempts(db) == []


def test_start_sign_in_redirects_to_the_provider(auth_client: TestClient, oidc_provider: str):
    discovery = httpx2.get(f"{oidc_provider}/.well-known/openid-configuration").json()

    response = auth_client.get("/api/auth/login", follow_redirects=False)

    assert response.status_code == 302
    location = response.headers["location"]
    assert location.startswith(discovery["authorization_endpoint"])
    query = parse_qs(urlsplit(location).query)
    assert query["response_type"] == ["code"]
    assert query["client_id"] == ["low-and-slow-dev"]
    assert query["code_challenge_method"] == ["S256"]
    assert query["code_challenge"][0]
    assert query["state"][0]
    assert query["nonce"][0]
    assert query["redirect_uri"] == ["https://testserver/api/auth/callback"]
    assert query["scope"] == ["openid profile email"]
    cookie = _set_cookies(response)["lsl_signin"]
    assert "Path=/api/auth" in cookie
    assert "Max-Age=600" in cookie
    assert "HttpOnly" in cookie
    assert "Secure" in cookie
    assert "SameSite=lax" in cookie


def test_shown_language_is_sent_to_the_provider(auth_client: TestClient):
    response = auth_client.get("/api/auth/login?language=it", follow_redirects=False)

    assert parse_qs(urlsplit(response.headers["location"]).query)["ui_locales"] == ["it"]


def test_sign_in_completes(auth_client: TestClient, oidc_provider: str):
    response = sign_in(auth_client, oidc_provider, return_to="/status")

    assert response.status_code == 302
    assert response.headers["location"] == "/status"
    cookies = _set_cookies(response)
    session_cookie = cookies["lsl_session"]
    assert "HttpOnly" in session_cookie
    assert "Secure" in session_cookie
    assert "SameSite=lax" in session_cookie
    assert "Path=/;" in session_cookie or session_cookie.endswith("Path=/")
    assert "Max-Age=2592000" in session_cookie
    assert "Path=/api/auth" in cookies["lsl_signin"]

    me = auth_client.get("/api/me")
    assert me.status_code == 200
    assert me.json()["display_name"] == "Matteo"


def test_return_path_on_another_origin(auth_client: TestClient, oidc_provider: str):
    response = sign_in(auth_client, oidc_provider, return_to="https://evil.example/")

    assert response.status_code == 302
    assert response.headers["location"] == "/"


def test_provider_reports_an_error(
    auth_client: TestClient, oidc_provider: str, db_session: DbSession
):
    response = sign_in(auth_client, oidc_provider, deny=True)

    _assert_failed(response, db_session)


def test_state_does_not_match(auth_client: TestClient, db_session: DbSession):
    login = auth_client.get("/api/auth/login", follow_redirects=False)
    callback = urlsplit(authorize(login))
    query = {k: v[0] for k, v in parse_qs(callback.query).items()}
    query["state"] = "not-the-state"

    response = auth_client.get(f"{callback.path}?{urlencode(query)}", follow_redirects=False)

    _assert_failed(response, db_session)


def test_callback_replayed_fails(auth_client: TestClient, db_session: DbSession):
    login = auth_client.get("/api/auth/login", follow_redirects=False)
    attempt_id = auth_client.cookies["lsl_signin"]
    callback = authorize(login)
    assert auth_client.get(callback, follow_redirects=False).headers["location"] == "/"
    assert len(_sessions(db_session)) == 1
    assert _attempts(db_session) == []

    # The browser's own lsl_signin cookie is sent again with the same code and state.
    replay = auth_client.get(
        callback, headers={"Cookie": f"lsl_signin={attempt_id}"}, follow_redirects=False
    )

    assert replay.status_code == 302
    assert replay.headers["location"] == FAILED
    assert "lsl_session" not in _set_cookies(replay)
    assert len(_sessions(db_session)) == 1


def test_callback_without_the_signin_cookie_fails(auth_client: TestClient, db_session: DbSession):
    login = auth_client.get("/api/auth/login", follow_redirects=False)
    callback = authorize(login)
    auth_client.cookies.delete("lsl_signin")

    response = auth_client.get(callback, follow_redirects=False)

    # No cookie names no attempt: it is left for the purge at the next login.
    _assert_failed(response, db_session, attempt_loaded=False)


def test_expired_attempt_fails(auth_client: TestClient, db_session: DbSession):
    clock = MovableClock()
    auth_client.app.dependency_overrides[get_clock] = lambda: clock  # type: ignore[attr-defined]
    login = auth_client.get("/api/auth/login", follow_redirects=False)
    callback = authorize(login)
    clock.now += timedelta(minutes=10, seconds=1)

    response = auth_client.get(callback, follow_redirects=False)

    _assert_failed(response, db_session)


def test_first_sign_in_creates_a_user(
    auth_client: TestClient, oidc_provider: str, db_session: DbSession
):
    sign_in(auth_client, oidc_provider)

    user = _user(db_session, oidc_provider)
    assert user.display_name == "Matteo"
    assert user.email == "matteo@example.com"
    assert user.language is None
    assert [s.user_id for s in _sessions(db_session)] == [user.id]


def test_second_sign_in_reuses_the_user(
    auth_client: TestClient, oidc_provider: str, db_session: DbSession
):
    sign_in(auth_client, oidc_provider)
    sign_in(auth_client, oidc_provider)

    users = list(
        db_session.scalars(
            select(User).where(User.issuer == oidc_provider, User.subject == "matteo")
        )
    )
    assert len(users) == 1
    sessions = _sessions(db_session)
    assert len(sessions) == 2
    assert {s.user_id for s in sessions} == {users[0].id}


def test_choice_overwrites_saved_language(
    auth_client: TestClient, oidc_provider: str, db_session: DbSession
):
    make_user(db_session, now=datetime.now(UTC), issuer=oidc_provider, language="it")

    sign_in(auth_client, oidc_provider, language="en", set_language="true")

    assert _user(db_session, oidc_provider).language == "en"


def test_shown_language_fills_only_a_missing_one(
    auth_client: TestClient, oidc_provider: str, db_session: DbSession
):
    sign_in(auth_client, oidc_provider, language="it")
    assert _user(db_session, oidc_provider).language == "it"

    make_user(db_session, now=datetime.now(UTC), issuer=oidc_provider, subject="ann", language="en")
    sign_in(auth_client, oidc_provider, sub="ann", language="it")
    assert _user(db_session, oidc_provider, "ann").language == "en"


def test_no_provider_token_reaches_the_browser(auth_client: TestClient):
    login = auth_client.get("/api/auth/login", follow_redirects=False)
    callback = auth_client.get(authorize(login), follow_redirects=False)
    assert callback.headers["location"] == "/"

    cookie_names: set[str] = set()
    for response in (login, callback):
        cookie_names |= _set_cookies(response).keys()
        exposed = [response.text, *response.headers.values()]
        for value in exposed:
            for marker in ("eyJ", "access_token", "refresh_token", "id_token"):
                assert marker not in value
    assert cookie_names == {"lsl_signin", "lsl_session"}


def test_unreachable_provider_fails_the_sign_in(client: TestClient):
    settings = Settings(oidc_issuer="http://127.0.0.1:9", public_origin="https://testserver")
    client.app.dependency_overrides[get_settings] = lambda: settings  # type: ignore[attr-defined]

    response = client.get("/api/auth/login", follow_redirects=False)

    assert response.status_code == 302
    assert response.headers["location"] == FAILED
    assert "lsl_signin" not in _set_cookies(response)


def test_unexpected_error_after_the_attempt_is_taken_fails_cleanly(
    auth_client: TestClient, db_session: DbSession, monkeypatch: pytest.MonkeyPatch
):
    def boom(*args, **kwargs):
        raise RuntimeError("database trouble")

    monkeypatch.setattr(service, "upsert_user", boom)
    login = auth_client.get("/api/auth/login", follow_redirects=False)

    response = auth_client.get(authorize(login), follow_redirects=False)

    _assert_failed(response, db_session)


def test_duplicate_user_insert_fails_cleanly(
    auth_client: TestClient,
    oidc_provider: str,
    db_session: DbSession,
    monkeypatch: pytest.MonkeyPatch,
):
    # Two tabs finishing a first sign-in for the same new subject: the second insert collides.
    def racing_upsert(db: DbSession, **kwargs):
        make_user(db, now=kwargs["now"], issuer=kwargs["issuer"], subject="race")
        return make_user(db, now=kwargs["now"], issuer=kwargs["issuer"], subject="race")

    monkeypatch.setattr(service, "upsert_user", racing_upsert)
    login = auth_client.get("/api/auth/login", follow_redirects=False)

    response = auth_client.get(authorize(login), follow_redirects=False)

    _assert_failed(response, db_session)
    assert list(db_session.scalars(select(User).where(User.subject == "race"))) == []


def test_bad_set_language_is_tolerated(auth_client: TestClient, oidc_provider: str, db_session):
    response = auth_client.get(
        "/api/auth/login",
        params={"language": "en", "set_language": "maybe"},
        follow_redirects=False,
    )

    assert response.status_code == 302
    assert response.headers["location"].startswith(oidc_provider)
    [attempt] = _attempts(db_session)
    assert attempt.set_language is False
