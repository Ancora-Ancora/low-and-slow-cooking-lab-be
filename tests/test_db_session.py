import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from low_and_slow_be.core import db
from low_and_slow_be.core.config import get_settings
from low_and_slow_be.main import create_app


@pytest.fixture
def scratch(db_engine: Engine, monkeypatch: pytest.MonkeyPatch):
    """A session bound to a connection whose outer transaction is rolled back at the end."""
    with db_engine.connect() as conn:
        outer = conn.begin()
        conn.execute(text("CREATE TEMP TABLE scratch (id integer) ON COMMIT DROP"))
        session = Session(bind=conn, join_transaction_mode="create_savepoint")
        monkeypatch.setattr(db, "get_sessionmaker", lambda: lambda: session)
        yield session
        session.close()
        outer.rollback()


def _count(session: Session) -> int:
    return session.execute(text("SELECT count(*) FROM scratch")).scalar_one()


def test_session_commits_after_success(scratch: Session):
    gen = db.get_session()
    session = next(gen)
    session.execute(text("INSERT INTO scratch VALUES (1)"))
    with pytest.raises(StopIteration):
        next(gen)
    assert _count(scratch) == 1


def test_session_rolls_back_on_error(scratch: Session):
    gen = db.get_session()
    session = next(gen)
    session.execute(text("INSERT INTO scratch VALUES (1)"))
    with pytest.raises(ValueError):
        gen.throw(ValueError("boom"))
    assert _count(scratch) == 0


def test_health_ignores_an_unreachable_database(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://x:y@127.0.0.1:1/none")
    caches = (get_settings, db.get_engine, db.get_sessionmaker)
    for cache in caches:
        cache.cache_clear()
    try:
        response = TestClient(create_app()).get("/api/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}
    finally:
        monkeypatch.undo()
        for cache in caches:
            cache.cache_clear()
