from fastapi import APIRouter

from low_and_slow_be.accounts import service
from low_and_slow_be.accounts.schemas import Me, MeUpdate
from low_and_slow_be.core.auth import CurrentUser
from low_and_slow_be.core.db import SessionDep

me_router = APIRouter(prefix="/me", tags=["me"])


def _me(user: CurrentUser) -> Me:
    return Me(display_name=user.display_name, language=user.language)  # type: ignore[arg-type]


@me_router.get("", response_model=Me)
def get_me(user: CurrentUser, session: SessionDep) -> Me:
    return _me(user)


@me_router.patch("", response_model=Me)
def update_me(body: MeUpdate, user: CurrentUser, session: SessionDep) -> Me:
    return _me(service.set_language(session, user, body.language))
