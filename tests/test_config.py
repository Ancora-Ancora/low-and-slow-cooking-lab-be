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
    for name in ("DATABASE_URL", "TEST_DATABASE_URL", "LOG_LEVEL", "LOG_FORMAT"):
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
