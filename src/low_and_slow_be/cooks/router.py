from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query

from low_and_slow_be.catalog.router import SearchQuery
from low_and_slow_be.cooks import schemas, service
from low_and_slow_be.core.auth import CurrentUser
from low_and_slow_be.core.clock import Clock, get_clock
from low_and_slow_be.core.db import SessionDep
from low_and_slow_be.core.errors import _PROBLEM_CONTENT, ProblemDetails

R409 = {
    409: {
        "model": ProblemDetails,
        "description": "The ids are not exactly the user's cooks",
        "content": _PROBLEM_CONTENT,
    }
}
R404 = {
    404: {
        "model": ProblemDetails,
        "description": "Not found (or another user's cook)",
        "content": _PROBLEM_CONTENT,
    }
}

cooks_router = APIRouter(prefix="/cooks", tags=["cooks"])

# Not pattern-checked: an id that names none of the user's cooks answers 404, whatever it is.
CookId = Annotated[str, Path()]
ClockDep = Annotated[Clock, Depends(get_clock)]


@cooks_router.get("", summary="List the user's cooks")
def list_cooks(
    user: CurrentUser,
    session: SessionDep,
    order: schemas.CookListOrder = "custom",
    q: SearchQuery | None = None,
    animal: Annotated[str | None, Query()] = None,
    method: Annotated[str | None, Query()] = None,
    cut: Annotated[str | None, Query()] = None,
) -> list[schemas.Cook]:
    return service.list_cooks(session, user, order, q, animal, method, cut)


@cooks_router.get("/facets", summary="List the animals and methods of the user's cooks")
def facets(user: CurrentUser, session: SessionDep) -> schemas.CookFacets:
    return service.facets(session, user)


@cooks_router.put("/order", status_code=204, responses=R409, summary="Set the custom order")
def set_order(body: schemas.CookOrder, user: CurrentUser, session: SessionDep) -> None:
    service.set_order(session, user, body.ids)


@cooks_router.post("", status_code=201, summary="Create a cook")
def create_cook(
    body: schemas.CookCreate, user: CurrentUser, session: SessionDep, clock: ClockDep
) -> schemas.Cook:
    now = clock()
    return service.create_cook(session, user, body, now.date(), now=now)


@cooks_router.get("/{cook_id}", responses=R404, summary="Read one cook")
def get_cook(cook_id: CookId, user: CurrentUser, session: SessionDep) -> schemas.Cook:
    return service.get_cook(session, user, cook_id)


@cooks_router.patch("/{cook_id}", responses=R404, summary="Edit a cook")
def update_cook(
    cook_id: CookId,
    body: schemas.CookUpdate,
    user: CurrentUser,
    session: SessionDep,
    clock: ClockDep,
) -> schemas.Cook:
    return service.update_cook(session, user, cook_id, body, now=clock())


@cooks_router.post(
    "/{cook_id}/cooked-again", responses=R404, summary="Log that the cook was made again"
)
def cooked_again(
    cook_id: CookId,
    body: schemas.CookedAgain,
    user: CurrentUser,
    session: SessionDep,
    clock: ClockDep,
) -> schemas.Cook:
    now = clock()
    return service.cooked_again(session, user, cook_id, body, now.date(), now=now)


@cooks_router.delete("/{cook_id}", responses=R404, status_code=204, summary="Delete a cook")
def delete_cook(cook_id: CookId, user: CurrentUser, session: SessionDep) -> None:
    service.delete_cook(session, user, cook_id)
