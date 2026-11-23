import hashlib
import logging
import secrets
import unicodedata
import uuid
from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, get_args
from urllib.parse import urlencode

from sqlalchemy import delete, select
from sqlalchemy.orm import Session as DbSession

from low_and_slow_be.accounts.models import Session, SignInAttempt, User
from low_and_slow_be.accounts.schemas import Language, Units

if TYPE_CHECKING:
    from low_and_slow_be.accounts.oidc import OidcClient
    from low_and_slow_be.core.config import Settings

logger = logging.getLogger(__name__)

SESSION_MAX_AGE = timedelta(days=30)
SESSION_TOUCH_INTERVAL = timedelta(hours=1)
SIGN_IN_ATTEMPT_MAX_AGE = timedelta(minutes=10)
RETURN_TO_MAX_LENGTH = 2048
LANGUAGES: frozenset[str] = frozenset(get_args(Language))


class SignInFailed(Exception):
    """A sign-in cannot complete. The message is for the log only, never for the browser."""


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


def logout_redirect(settings: "Settings", end_session_endpoint: str | None) -> str:
    """Where the browser goes after sign-out: the provider's end-session, or /welcome."""
    if end_session_endpoint is None:
        return "/welcome"
    query = urlencode(
        {
            "client_id": settings.oidc_client_id,
            "post_logout_redirect_uri": f"{settings.public_origin}/welcome",
        }
    )
    return f"{end_session_endpoint}?{query}"


def update_me(db: DbSession, user: User, language: Language | None, units: Units | None) -> User:
    if language is not None:
        user.language = language
    if units is not None:
        user.units = units
    db.flush()
    return user


def normalise_return_to(value: str | None) -> str:
    """Keep only a path on this origin (design D6); anything else becomes `/`."""
    if (
        not value
        or len(value) > RETURN_TO_MAX_LENGTH
        or not value.startswith("/")
        or value.startswith(("//", "/\\"))
        or any(unicodedata.category(char) == "Cc" for char in value)
    ):
        return "/"
    return value


def normalise_language(value: str | None) -> Language | None:
    return value if value in LANGUAGES else None  # type: ignore[return-value]


def display_name_from(claims: Mapping[str, Any]) -> str:
    for name in ("name", "email", "sub"):
        value = claims.get(name)
        if isinstance(value, str) and value.strip():
            return value
    return str(claims["sub"])


def start_sign_in(
    db: DbSession,
    *,
    return_to: str | None,
    language: str | None,
    set_language: bool,
    now: datetime,
) -> SignInAttempt:
    """Purge expired attempts and record a new one with fresh state, nonce and PKCE verifier."""
    db.execute(
        delete(SignInAttempt).where(SignInAttempt.created_at < now - SIGN_IN_ATTEMPT_MAX_AGE)
    )
    attempt = SignInAttempt(
        id=uuid.uuid4(),
        state=secrets.token_urlsafe(32),
        nonce=secrets.token_urlsafe(32),
        code_verifier=secrets.token_urlsafe(64),
        return_to=normalise_return_to(return_to),
        language=normalise_language(language),
        set_language=set_language,
        created_at=now,
    )
    db.add(attempt)
    db.flush()
    return attempt


def finish_sign_in(
    db: DbSession,
    *,
    attempt_id: str | None,
    state: str | None,
    code: str | None,
    error: str | None,
    oidc: "OidcClient",
    now: datetime,
) -> tuple[str, str]:
    """Complete the attempt named by the browser's cookie; return (session token, return_to).

    The attempt is deleted as soon as it is loaded, whatever the outcome, so it is single use.
    Any other error after that becomes `SignInFailed` too. The caller must commit even when
    this raises `SignInFailed`.
    """
    attempt = _take_attempt(db, attempt_id)
    if attempt is None:
        raise SignInFailed("no sign-in attempt for this browser")
    # Everything after the deletion runs in a savepoint: a failure undoes only its own writes,
    # so the caller can still commit the deletion and answer the failure redirect.
    savepoint = db.begin_nested()
    try:
        result = _complete_sign_in(
            db, attempt, state=state, code=code, error=error, oidc=oidc, now=now
        )
    except SignInFailed:
        savepoint.rollback()
        raise
    except Exception as exc:
        savepoint.rollback()
        logger.exception("unexpected error while finishing a sign-in")
        raise SignInFailed(f"unexpected error: {type(exc).__name__}") from exc
    savepoint.commit()
    return result


def _complete_sign_in(
    db: DbSession,
    attempt: SignInAttempt,
    *,
    state: str | None,
    code: str | None,
    error: str | None,
    oidc: "OidcClient",
    now: datetime,
) -> tuple[str, str]:
    if now - attempt.created_at > SIGN_IN_ATTEMPT_MAX_AGE:
        raise SignInFailed("sign-in attempt expired")
    if error is not None:
        raise SignInFailed(f"provider answered error={error[:64]!r}")
    if not state or not secrets.compare_digest(state.encode(), attempt.state.encode()):
        raise SignInFailed("state does not match")
    if not code:
        raise SignInFailed("no authorization code")
    claims = oidc.redeem(code=code, code_verifier=attempt.code_verifier, nonce=attempt.nonce)
    user = upsert_user(
        db,
        issuer=oidc.issuer,
        claims=claims,
        language=normalise_language(attempt.language),
        set_language=attempt.set_language,
        now=now,
    )
    return create_session(db, user, now), attempt.return_to


def _take_attempt(db: DbSession, attempt_id: str | None) -> SignInAttempt | None:
    """Delete and return the attempt in one statement, so concurrent callbacks get it once."""
    try:
        key = uuid.UUID(attempt_id) if attempt_id else None
    except ValueError:
        return None
    if key is None:
        return None
    return db.scalars(
        delete(SignInAttempt).where(SignInAttempt.id == key).returning(SignInAttempt)
    ).one_or_none()


def upsert_user(
    db: DbSession,
    *,
    issuer: str,
    claims: Mapping[str, Any],
    language: Language | None,
    set_language: bool,
    now: datetime,
) -> User:
    """Create or refresh the user of `(issuer, sub)` and apply the language rules (design D6)."""
    subject = claims["sub"]
    email = claims.get("email")
    email = email if isinstance(email, str) else None
    user = db.scalars(
        select(User).where(User.issuer == issuer, User.subject == subject)
    ).one_or_none()
    if user is None:
        user = User(
            id=uuid.uuid4(),
            issuer=issuer,
            subject=subject,
            language=language,
            created_at=now,
            email=email,
            display_name=display_name_from(claims),
            last_sign_in_at=now,
        )
        db.add(user)
    else:
        user.email = email
        user.display_name = display_name_from(claims)
        user.last_sign_in_at = now
        if language is not None and (set_language or user.language is None):
            user.language = language
    db.flush()
    return user
