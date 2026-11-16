from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from oidc_provider import auth_client, oidc_provider  # noqa: F401  (fixtures)
from sqlalchemy import Connection, Engine, create_engine, make_url, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from low_and_slow_be.core.config import Settings, get_settings
from low_and_slow_be.core.db import get_session
from low_and_slow_be.main import create_app

BE_ROOT = Path(__file__).resolve().parent.parent


def alembic_config(connection: Connection) -> Config:
    config = Config(str(BE_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BE_ROOT / "migrations"))
    config.attributes["connection"] = connection
    return config


_LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}


def _database_identity(url: str) -> tuple[str, int, str | None]:
    """(host, port, database) of a PostgreSQL URL, ignoring driver and credentials.

    Every loopback spelling maps to one host, and a missing port to 5432.
    """
    parsed = make_url(url)
    host = (parsed.host or "localhost").lower()
    if host in _LOOPBACK_HOSTS:
        host = "localhost"
    return host, parsed.port or 5432, parsed.database


def check_test_database(settings: Settings) -> None:
    """Refuse to run destructive migrations against the development database."""
    if _database_identity(settings.test_database_url) == _database_identity(settings.database_url):
        raise RuntimeError(
            "test_database_url equals database_url: refusing to run 'alembic downgrade base' "
            "against the development database. Set TEST_DATABASE_URL to a separate database."
        )


@pytest.fixture(scope="session")
def db_engine() -> Iterator[Engine]:
    settings = get_settings()
    check_test_database(settings)
    engine = create_engine(settings.test_database_url)
    try:
        with engine.connect() as probe:
            probe.execute(text("SELECT 1"))
    except OperationalError as exc:
        engine.dispose()
        pytest.fail(
            "Cannot connect to the test database. Start PostgreSQL with "
            f"'docker compose up -d' in the orchestrator repo. ({exc.orig})",
            pytrace=False,
        )
    with engine.begin() as conn:
        config = alembic_config(conn)
        command.downgrade(config, "base")
        command.upgrade(config, "head")
    yield engine
    engine.dispose()


@pytest.fixture
def db_session(db_engine: Engine) -> Iterator[Session]:
    with db_engine.connect() as conn:
        outer = conn.begin()
        session = Session(bind=conn, join_transaction_mode="create_savepoint")
        try:
            yield session
        finally:
            session.close()
            outer.rollback()


@pytest.fixture
def app_client() -> Iterator[TestClient]:
    """A TestClient on a fresh app, without the database. DB tests use `client`."""
    with TestClient(create_app()) as test_client:
        yield test_client


@pytest.fixture
def client(db_session: Session) -> Iterator[TestClient]:
    app = create_app()

    def override() -> Iterator[Session]:
        yield db_session

    app.dependency_overrides[get_session] = override
    with TestClient(app) as test_client:
        yield test_client
