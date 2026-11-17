import uuid
from datetime import UTC, datetime

import pytest
from alembic import command
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from conftest import alembic_config
from sqlalchemy import Engine, inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DbSession

from low_and_slow_be.accounts.models import Session, User

TABLES = {"users", "sessions", "sign_in_attempts"}


def _user(**overrides) -> User:
    values = {
        "issuer": "https://issuer.example",
        "subject": "sub-1",
        "display_name": "Ada",
        "created_at": datetime.now(UTC),
        "last_sign_in_at": datetime.now(UTC),
    }
    return User(**{**values, **overrides})


def test_tables_exist(db_session: DbSession):
    assert TABLES <= set(inspect(db_session.connection()).get_table_names())


def test_unknown_language_is_rejected(db_session: DbSession):
    db_session.add(_user(language="fr"))
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_issuer_and_subject_are_unique(db_session: DbSession):
    db_session.add(_user())
    db_session.add(_user())
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_deleting_a_user_deletes_their_sessions(db_session: DbSession):
    user = _user()
    now = datetime.now(UTC)
    user.sessions.append(Session(token_hash="h" * 64, created_at=now, last_used_at=now))
    db_session.add(user)
    db_session.flush()
    user_id: uuid.UUID = user.id
    db_session.execute(text("DELETE FROM users WHERE id = :id"), {"id": user_id})
    count = db_session.execute(text("SELECT count(*) FROM sessions")).scalar_one()
    assert count == 0


def test_downgrade_one_step_drops_the_tables(db_engine: Engine):
    with db_engine.begin() as conn:
        config = alembic_config(conn)
        command.downgrade(config, "06224cfb6d59")  # the revision before the accounts tables
        assert not TABLES & set(inspect(conn).get_table_names())
        command.upgrade(config, "head")
        assert MigrationContext.configure(conn).get_current_revision() == (
            ScriptDirectory.from_config(config).get_current_head()
        )
