import pytest
from pydantic import ValidationError

from low_and_slow_be.core.config import Settings, get_settings

DEV_URL = (
    "postgresql+psycopg://low_and_slow:low_and_slow@localhost:5432/low-and-slow-cooking-lab-dev"
)
TEST_URL = (
    "postgresql+psycopg://low_and_slow:low_and_slow@localhost:5432/low-and-slow-cooking-lab-test"
)


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch, tmp_path):
    # Run from an empty directory so get_settings() never reads a developer's real .env.
    monkeypatch.chdir(tmp_path)
    for name in (
        "DATABASE_URL",
        "TEST_DATABASE_URL",
        "LOG_LEVEL",
        "LOG_FORMAT",
        "OIDC_ISSUER",
        "OIDC_CLIENT_ID",
        "OIDC_CLIENT_SECRET",
        "PUBLIC_ORIGIN",
        "SESSION_COOKIE_SECURE",
    ):
        monkeypatch.delenv(name, raising=False)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_defaults_point_at_the_compose_databases():
    settings = Settings(_env_file=None)
    assert settings.database_url == DEV_URL
    assert settings.test_database_url == TEST_URL
    assert settings.log_level == "INFO"
    assert settings.log_format == "text"


def test_environment_overrides(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:p@db:5432/x")
    monkeypatch.setenv("LOG_FORMAT", "json")
    settings = Settings(_env_file=None)
    assert settings.database_url == "postgresql+psycopg://u:p@db:5432/x"
    assert settings.log_format == "json"


def test_get_settings_is_cached():
    assert get_settings() is get_settings()


def test_invalid_log_format_is_rejected(monkeypatch):
    monkeypatch.setenv("LOG_FORMAT", "xml")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_log_level_is_case_insensitive(monkeypatch):
    monkeypatch.setenv("LOG_LEVEL", "debug")
    settings = Settings(_env_file=None)
    assert settings.log_level == "DEBUG"


def test_unknown_log_level_is_rejected(monkeypatch):
    monkeypatch.setenv("LOG_LEVEL", "verbose")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_auth_settings_defaults():
    settings = Settings(_env_file=None)
    assert settings.oidc_issuer == "http://localhost:9400"
    assert settings.oidc_client_id == "low-and-slow-dev"
    assert settings.oidc_client_secret == "dev-secret"
    assert settings.public_origin == "http://localhost:5173"
    assert settings.session_cookie_secure is True
    assert settings.redirect_uri == "http://localhost:5173/api/auth/callback"


def test_auth_settings_from_environment(monkeypatch):
    monkeypatch.setenv("OIDC_ISSUER", "https://idp.example")
    monkeypatch.setenv("PUBLIC_ORIGIN", "https://lab.example")
    monkeypatch.setenv("SESSION_COOKIE_SECURE", "false")
    settings = Settings(_env_file=None)
    assert settings.oidc_issuer == "https://idp.example"
    assert settings.session_cookie_secure is False
    assert settings.redirect_uri == "https://lab.example/api/auth/callback"


def test_public_origin_trailing_slash_is_stripped():
    settings = Settings(public_origin="https://host/")

    assert settings.public_origin == "https://host"
    assert settings.redirect_uri == "https://host/api/auth/callback"
