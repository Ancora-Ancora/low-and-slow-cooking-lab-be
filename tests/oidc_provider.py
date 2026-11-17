"""A real OIDC provider (oidc-provider-mock) for the sign-in tests, and helpers to drive it."""

from collections.abc import Iterator
from urllib.parse import urlsplit

import httpx2
import pytest
from fastapi.testclient import TestClient
from oidc_provider_mock import User, run_server_in_thread
from sqlalchemy.orm import Session

from low_and_slow_be.core.config import Settings, get_settings
from low_and_slow_be.core.db import get_session
from low_and_slow_be.main import create_app

PUBLIC_ORIGIN = "https://testserver"


@pytest.fixture(scope="session")
def oidc_provider() -> Iterator[str]:
    """Start the mock provider on a free port and yield its issuer."""
    with run_server_in_thread(
        port=0,
        user_claims=[User(sub="matteo", claims={"name": "Matteo", "email": "matteo@example.com"})],
    ) as server:
        yield f"http://localhost:{server.server_port}"


@pytest.fixture
def auth_client(
    db_session: Session, oidc_provider: str, monkeypatch: pytest.MonkeyPatch
) -> Iterator[TestClient]:
    """A DB TestClient over https (so `Secure` cookies are sent) pointed at the mock provider."""
    # OriginCheckMiddleware reads the settings once in create_app, not through the override.
    monkeypatch.setenv("PUBLIC_ORIGIN", PUBLIC_ORIGIN)
    get_settings.cache_clear()
    app = create_app()
    settings = Settings(oidc_issuer=oidc_provider, public_origin=PUBLIC_ORIGIN)

    def override_session() -> Iterator[Session]:
        yield db_session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_settings] = lambda: settings
    with TestClient(app, base_url=PUBLIC_ORIGIN) as test_client:
        yield test_client
    get_settings.cache_clear()


def authorize(login: httpx2.Response, *, sub: str = "matteo", deny: bool = False) -> str:
    """Complete the provider's authorization page for the login redirect.

    Returns the path and query of the callback the provider redirects to.
    """
    assert login.status_code == 302, login.text
    form = {"action": "deny"} if deny else {"sub": sub}
    answer = httpx2.post(login.headers["location"], data=form, follow_redirects=False)
    assert answer.status_code == 302, answer.text
    callback = urlsplit(answer.headers["location"])
    assert f"{callback.scheme}://{callback.netloc}" == PUBLIC_ORIGIN
    return f"{callback.path}?{callback.query}"


def sign_in(
    client: TestClient, issuer: str, *, sub: str = "matteo", deny: bool = False, **login_params
) -> httpx2.Response:
    """Run the whole sign-in against the provider at `issuer`; return the callback response."""
    login = client.get("/api/auth/login", params=login_params, follow_redirects=False)
    assert login.headers["location"].startswith(issuer)
    return client.get(authorize(login, sub=sub, deny=deny), follow_redirects=False)
