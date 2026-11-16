import hashlib
import secrets
import uuid
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from low_and_slow_be.accounts.models import Session, User
from low_and_slow_be.accounts.schemas import Language

SESSION_MAX_AGE = timedelta(days=30)
SESSION_TOUCH_INTERVAL = timedelta(hours=1)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(db: DbSession, user: User, now: datetime) -> str:
    """Open a session for `user` and return the raw token; only its hash is stored."""
    token = secrets.token_urlsafe(32)
    db.add(
        Session(
            id=uuid.uuid4(),
            token_hash=hash_token(token),
            user_id=user.id,
            created_at=now,
            last_used_at=now,
        )
    )
    db.flush()
    return token


def resolve_session(db: DbSession, token: str, now: datetime) -> tuple[User, bool] | None:
    """The user of a live session, and whether `last_used_at` was written (sliding expiry)."""
    row = db.scalars(select(Session).where(Session.token_hash == hash_token(token))).one_or_none()
    if row is None or now - row.last_used_at > SESSION_MAX_AGE:
        return None
    touched = now - row.last_used_at > SESSION_TOUCH_INTERVAL
    if touched:
        row.last_used_at = now
        db.flush()
    return row.user, touched


def delete_session(db: DbSession, token: str) -> None:
    row = db.scalars(select(Session).where(Session.token_hash == hash_token(token))).one_or_none()
    if row is not None:
        db.delete(row)
        db.flush()


def set_language(db: DbSession, user: User, language: Language) -> User:
    user.language = language
    db.flush()
    return user
