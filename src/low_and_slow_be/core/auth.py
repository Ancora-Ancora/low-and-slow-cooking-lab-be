from typing import Annotated

from fastapi import Depends, Request, Response

from low_and_slow_be.accounts.models import User
from low_and_slow_be.accounts.service import SESSION_MAX_AGE, resolve_session
from low_and_slow_be.core.clock import Clock, get_clock
from low_and_slow_be.core.config import Settings, get_settings
from low_and_slow_be.core.db import SessionDep
from low_and_slow_be.core.errors import Unauthorized

SESSION_COOKIE = "lsl_session"


def set_session_cookie(response: Response, token: str, settings: Settings) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=int(SESSION_MAX_AGE.total_seconds()),
        path="/",
        secure=settings.session_cookie_secure,
        httponly=True,
        samesite="lax",
    )


def clear_session_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        SESSION_COOKIE,
        path="/",
        secure=settings.session_cookie_secure,
        httponly=True,
        samesite="lax",
    )


def require_user(
    request: Request,
    response: Response,
    session: SessionDep,
    settings: Annotated[Settings, Depends(get_settings)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> User:
    token = request.cookies.get(SESSION_COOKIE)
    resolved = resolve_session(session, token, clock()) if token else None
    if resolved is None:
        raise Unauthorized("Sign-in required")
    user, touched = resolved
    if touched:
        set_session_cookie(response, token, settings)  # type: ignore[arg-type]
    return user


CurrentUser = Annotated[User, Depends(require_user)]
