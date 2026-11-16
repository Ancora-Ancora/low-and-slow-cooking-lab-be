from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient
from oidc_provider import sign_in

from low_and_slow_be.accounts.service import logout_redirect
from low_and_slow_be.core.config import Settings


def test_sign_out(auth_client: TestClient, oidc_provider: str):
    sign_in(auth_client, oidc_provider)
    token = auth_client.cookies["lsl_session"]

    response = auth_client.post("/api/auth/logout")

    assert response.status_code == 200
    set_cookie = response.headers["set-cookie"]
    assert "lsl_session=" in set_cookie and "Max-Age=0" in set_cookie
    redirect_to = response.json()["redirect_to"]
    parts = urlsplit(redirect_to)
    assert redirect_to.startswith(oidc_provider)
    query = parse_qs(parts.query)
    assert query["client_id"] == ["low-and-slow-dev"]
    assert query["post_logout_redirect_uri"] == ["https://testserver/welcome"]
    assert "id_token_hint" not in query

    auth_client.cookies.clear()
    auth_client.cookies.set("lsl_session", token)
    assert auth_client.get("/api/me").status_code == 401


def test_sign_out_without_session_is_200(auth_client: TestClient):
    response = auth_client.post("/api/auth/logout")

    assert response.status_code == 200
    assert response.json()["redirect_to"]


def test_logout_redirect_without_end_session_endpoint():
    assert logout_redirect(Settings(), None) == "/welcome"


def test_cross_site_sign_out_keeps_the_session(auth_client: TestClient, oidc_provider: str):
    sign_in(auth_client, oidc_provider)

    response = auth_client.post("/api/auth/logout", headers={"Origin": "https://evil.example"})

    assert response.status_code == 403
    assert auth_client.get("/api/me").status_code == 200


def test_same_site_sign_out_ends_the_session(auth_client: TestClient, oidc_provider: str):
    sign_in(auth_client, oidc_provider)
    token = auth_client.cookies["lsl_session"]

    response = auth_client.post("/api/auth/logout", headers={"Origin": "https://testserver"})

    assert response.status_code == 200
    auth_client.cookies.clear()
    auth_client.cookies.set("lsl_session", token)
    assert auth_client.get("/api/me").status_code == 401
