import secrets
import uuid
from datetime import datetime

from sqlalchemy.orm import Session as DbSession

from low_and_slow_be.accounts.models import Session, User
from low_and_slow_be.accounts.service import hash_token


def make_user(
    db: DbSession,
    *,
    now: datetime,
    issuer: str = "http://issuer.test",
    subject: str = "matteo",
    display_name: str = "Matteo",
    language: str | None = None,
) -> User:
    user = User(
        issuer=issuer,
        subject=subject,
        email=None,
        display_name=display_name,
        language=language,
        created_at=now,
        last_sign_in_at=now,
    )
    db.add(user)
    db.flush()
    return user


def make_session(db: DbSession, user: User, *, last_used_at: datetime) -> str:
    """Insert a session row for `user` and return the raw token."""
    token = secrets.token_urlsafe(32)
    db.add(
        Session(
            id=uuid.uuid4(),
            token_hash=hash_token(token),
            user_id=user.id,
            created_at=last_used_at,
            last_used_at=last_used_at,
        )
    )
    db.flush()
    return token
