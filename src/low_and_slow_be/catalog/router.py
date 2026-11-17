from typing import Annotated

from fastapi import APIRouter, Depends

from low_and_slow_be.catalog import schemas, service
from low_and_slow_be.core.auth import CurrentUser
from low_and_slow_be.core.clock import Clock, get_clock
from low_and_slow_be.core.db import SessionDep

catalog_router = APIRouter(prefix="/catalog", tags=["catalog"])

ClockDep = Annotated[Clock, Depends(get_clock)]


@catalog_router.get("/animals", summary="List the animals")
def list_animals(user: CurrentUser, session: SessionDep) -> list[schemas.Animal]:
    return service.list_animals(session, user)


@catalog_router.get("/charts/{chart_id}", summary="Read a butcher chart with its cuts")
def get_chart(chart_id: str, user: CurrentUser, session: SessionDep) -> schemas.Chart:
    return service.get_chart(session, user, chart_id)


@catalog_router.get("/cuts/{cut_id}", summary="Read one cut")
def get_cut(cut_id: str, user: CurrentUser, session: SessionDep) -> schemas.CutDetail:
    return service.get_cut(session, user, cut_id)


@catalog_router.post("/animals", status_code=201, summary="Add a custom animal")
def add_animal(
    body: schemas.NameIn, user: CurrentUser, session: SessionDep, clock: ClockDep
) -> schemas.Animal:
    return service.add_animal(session, user, body.name, now=clock())


@catalog_router.post(
    "/charts/{chart_id}/cuts", status_code=201, summary="Add a custom cut to a butcher chart"
)
def add_cut(
    chart_id: str, body: schemas.NameIn, user: CurrentUser, session: SessionDep, clock: ClockDep
) -> schemas.CutDetail:
    return service.add_cut(session, user, chart_id, body.name, now=clock())
