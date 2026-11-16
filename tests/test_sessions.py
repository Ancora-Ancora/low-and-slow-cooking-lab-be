from datetime import UTC, datetime, timedelta

from accounts_factory import make_session, make_user
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from low_and_slow_be.accounts.models import Session
from low_and_slow_be.accounts.service import create_session, resolve_session

NOW = datetime(2026, 11, 16, 12, 0, tzinfo=UTC)


def _row(db: DbSession) -> Session:
    return db.scalars(select(Session)).one()


def test_session_used_29_days_later_is_valid_and_touched(db_session: DbSession):
    user = make_user(db_session, now=NOW)
    token = make_session(db_session, user, last_used_at=NOW - timedelta(days=29))

    result = resolve_session(db_session, token, NOW)

    assert result is not None
    assert result[0].id == user.id
    assert result[1] is True
    assert _row(db_session).last_used_at == NOW


def test_session_unused_for_more_than_30_days_is_rejected(db_session: DbSession):
    user = make_user(db_session, now=NOW)
    token = make_session(db_session, user, last_used_at=NOW - timedelta(days=30, seconds=1))

    assert resolve_session(db_session, token, NOW) is None


def test_touch_happens_at_most_once_an_hour(db_session: DbSession):
    user = make_user(db_session, now=NOW)
    used = NOW - timedelta(minutes=59)
    token = make_session(db_session, user, last_used_at=used)

    result = resolve_session(db_session, token, NOW)

    assert result is not None
    assert result[1] is False
    assert _row(db_session).last_used_at == used


def test_unknown_token_is_rejected(db_session: DbSession):
    assert resolve_session(db_session, "nope", NOW) is None


def test_only_the_hash_is_stored(db_session: DbSession):
    user = make_user(db_session, now=NOW)
    token = create_session(db_session, user, NOW)
    row = _row(db_session)

    values = [str(getattr(row, c.name)) for c in Session.__table__.columns]
    assert all(token not in value for value in values)
    assert resolve_session(db_session, token, NOW) is not None
