import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import RedirectResponse

from low_and_slow_be.accounts import service
from low_and_slow_be.accounts.oidc import OidcClient, get_oidc_client
from low_and_slow_be.accounts.schemas import LogoutResponse, Me, MeUpdate
from low_and_slow_be.core.auth import (
    SESSION_COOKIE,
    CurrentUser,
    clear_session_cookie,
    set_session_cookie,
)
from low_and_slow_be.core.clock import Clock, get_clock
from low_and_slow_be.core.config import Settings, get_settings
from low_and_slow_be.core.db import SessionDep

logger = logging.getLogger(__name__)

SIGNIN_COOKIE = "lsl_signin"
SIGNIN_COOKIE_PATH = "/api/auth"
SIGN_IN_FAILED_PATH = "/welcome?signin=failed"

SettingsDep = Annotated[Settings, Depends(get_settings)]
ClockDep = Annotated[Clock, Depends(get_clock)]
OidcDep = Annotated[OidcClient, Depends(get_oidc_client)]

_REDIRECT = {302: {"description": "Redirect (no body)", "content": None}}

auth_router = APIRouter(prefix="/auth", tags=["auth"])
me_router = APIRouter(prefix="/me", tags=["me"])


def _redirect(location: str) -> RedirectResponse:
    return RedirectResponse(location, status_code=302)


@auth_router.get(
    "/login",
    status_code=302,
    response_class=RedirectResponse,
    responses=_REDIRECT,
    summary="Start the sign-in at the provider",
)
def login(
    session: SessionDep,
    settings: SettingsDep,
    oidc: OidcDep,
    clock: ClockDep,
    return_to: str | None = None,
    language: str | None = None,
    set_language: str | None = None,
) -> RedirectResponse:
    attempt = service.start_sign_in(
        session,
        return_to=return_to,
        language=language,
        set_language=set_language == "true",
        now=clock(),
    )
    try:
        url = oidc.authorization_url(
            state=attempt.state,
            nonce=attempt.nonce,
            code_verifier=attempt.code_verifier,
            language=service.normalise_language(attempt.language),
        )
    except service.SignInFailed as exc:
        # The attempt row stays behind and is purged with the expired ones.
        logger.warning("sign-in could not start: %s", exc)
        return _redirect(SIGN_IN_FAILED_PATH)
    response = _redirect(url)
    response.set_cookie(
        SIGNIN_COOKIE,
        str(attempt.id),
        max_age=int(service.SIGN_IN_ATTEMPT_MAX_AGE.total_seconds()),
        path=SIGNIN_COOKIE_PATH,
        secure=settings.session_cookie_secure,
        httponly=True,
        samesite="lax",
    )
    return response


@auth_router.get(
    "/callback",
    status_code=302,
    response_class=RedirectResponse,
    responses=_REDIRECT,
    summary="Finish the sign-in when the provider redirects back",
)
def callback(
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    oidc: OidcDep,
    clock: ClockDep,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> RedirectResponse:
    try:
        token, return_to = service.finish_sign_in(
            session,
            attempt_id=request.cookies.get(SIGNIN_COOKIE),
            state=state,
            code=code,
            error=error,
            oidc=oidc,
            now=clock(),
        )
    except service.SignInFailed as exc:
        # Returning normally lets SessionDep commit the deletion of the attempt.
        logger.warning("sign-in failed: %s", exc)
        response = _redirect(SIGN_IN_FAILED_PATH)
    else:
        response = _redirect(return_to)
        set_session_cookie(response, token, settings)
    response.delete_cookie(
        SIGNIN_COOKIE,
        path=SIGNIN_COOKIE_PATH,
        secure=settings.session_cookie_secure,
        httponly=True,
        samesite="lax",
    )
    return response


@auth_router.post("/logout", response_model=LogoutResponse, summary="Sign out")
def logout(
    request: Request,
    response: Response,
    session: SessionDep,
    settings: SettingsDep,
    oidc: OidcDep,
) -> LogoutResponse:
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        service.delete_session(session, token)
    clear_session_cookie(response, settings)
    try:
        end_session = oidc.end_session_endpoint()
    except service.SignInFailed as exc:
        # The session is already gone; fall back to the welcome page.
        logger.warning("end-session endpoint unavailable: %s", exc)
        end_session = None
    return LogoutResponse(redirect_to=service.logout_redirect(settings, end_session))


def _me(user: CurrentUser) -> Me:
    return Me(display_name=user.display_name, language=user.language, units=user.units)  # type: ignore[arg-type]


@me_router.get("", response_model=Me)
def get_me(user: CurrentUser, session: SessionDep) -> Me:
    return _me(user)


@me_router.patch("", response_model=Me)
def update_me(body: MeUpdate, user: CurrentUser, session: SessionDep) -> Me:
    return _me(service.update_me(session, user, body.language, body.units))
