from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query
from pydantic import AfterValidator

from low_and_slow_be.catalog import schemas, service
from low_and_slow_be.core.auth import CurrentUser
from low_and_slow_be.core.clock import Clock, get_clock
from low_and_slow_be.core.db import SessionDep
from low_and_slow_be.core.errors import _PROBLEM_CONTENT, ProblemDetails


def _problem(description: str) -> dict:
    return {"model": ProblemDetails, "description": description, "content": _PROBLEM_CONTENT}


R403 = {403: _problem("Catalog entries cannot be changed")}
R404 = {404: _problem("Not found (or another user's addition)")}
R409 = {409: _problem("Duplicate name; `existing` points at the clash")}
R409_IN_USE = {409: _problem("Used by cooks; `cooks_in_use` counts them")}

catalog_router = APIRouter(prefix="/catalog", tags=["catalog"])


def _trimmed_query(value: str) -> str:
    value = value.strip()
    if not 1 <= len(value) <= 60:
        raise ValueError("q must be 1 to 60 characters long")
    if schemas.has_control_char(value):
        raise ValueError("q must not contain control characters")
    return value


# Path ids are not pattern-checked: an id that names no visible row answers 404, whatever it
# looks like (the repository never sends an impossible id, NUL included, to PostgreSQL).
ChartId = Annotated[str, Path()]
CutId = Annotated[str, Path()]
AnimalId = Annotated[str, Path()]

SearchQuery = Annotated[str, Query(), AfterValidator(_trimmed_query)]

ClockDep = Annotated[Clock, Depends(get_clock)]


@catalog_router.get("/animals", summary="List the animals")
def list_animals(user: CurrentUser, session: SessionDep) -> list[schemas.Animal]:
    return service.list_animals(session, user)


@catalog_router.get(
    "/charts/{chart_id}", responses=R404, summary="Read a butcher chart with its cuts"
)
def get_chart(chart_id: ChartId, user: CurrentUser, session: SessionDep) -> schemas.Chart:
    return service.get_chart(session, user, chart_id)


@catalog_router.get("/cuts/{cut_id}", responses=R404, summary="Read one cut")
def get_cut(cut_id: CutId, user: CurrentUser, session: SessionDep) -> schemas.CutDetail:
    return service.get_cut(session, user, cut_id)


@catalog_router.get("/search", summary="Search animals and cuts by name or synonym")
def search(q: SearchQuery, user: CurrentUser, session: SessionDep) -> schemas.SearchResult:
    return service.search(session, user, q)


@catalog_router.post("/animals", responses=R409, status_code=201, summary="Add a custom animal")
def add_animal(
    body: schemas.NameIn, user: CurrentUser, session: SessionDep, clock: ClockDep
) -> schemas.Animal:
    return service.add_animal(session, user, body.name, now=clock())


@catalog_router.post(
    "/charts/{chart_id}/cuts",
    status_code=201,
    responses={**R404, **R409},
    summary="Add a custom cut to a butcher chart",
)
def add_cut(
    chart_id: ChartId, body: schemas.NameIn, user: CurrentUser, session: SessionDep, clock: ClockDep
) -> schemas.CutDetail:
    return service.add_cut(session, user, chart_id, body.name, now=clock())


@catalog_router.patch(
    "/animals/{animal_id}", responses={**R403, **R404, **R409}, summary="Rename a custom animal"
)
def rename_animal(
    animal_id: AnimalId, body: schemas.NameIn, user: CurrentUser, session: SessionDep
) -> schemas.Animal:
    return service.rename_animal(session, user, animal_id, body.name)


@catalog_router.delete(
    "/animals/{animal_id}",
    responses={**R403, **R404, **R409_IN_USE},
    status_code=204,
    summary="Delete a custom animal",
)
def delete_animal(animal_id: AnimalId, user: CurrentUser, session: SessionDep) -> None:
    service.delete_animal(session, user, animal_id)


@catalog_router.patch(
    "/cuts/{cut_id}", responses={**R403, **R404, **R409}, summary="Rename a custom cut"
)
def rename_cut(
    cut_id: CutId, body: schemas.NameIn, user: CurrentUser, session: SessionDep
) -> schemas.CutDetail:
    return service.rename_cut(session, user, cut_id, body.name)


@catalog_router.delete(
    "/cuts/{cut_id}",
    responses={**R403, **R404, **R409_IN_USE},
    status_code=204,
    summary="Delete a custom cut",
)
def delete_cut(cut_id: CutId, user: CurrentUser, session: SessionDep) -> None:
    service.delete_cut(session, user, cut_id)
