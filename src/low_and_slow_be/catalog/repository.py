import uuid
from typing import Any

from sqlalchemy import ColumnElement, or_, select
from sqlalchemy.orm import Session

from low_and_slow_be.catalog.models import (
    Animal,
    ButcherChart,
    ButcheryStyle,
    Cut,
    CutPart,
    CutSynonym,
)


def visible(model: Any, user_id: uuid.UUID) -> ColumnElement[bool]:
    """Rows of the catalog (no owner) and the user's own additions."""
    return or_(model.owner_id.is_(None), model.owner_id == user_id)


def animals(db: Session, user_id: uuid.UUID) -> list[Animal]:
    stmt = (
        select(Animal)
        .where(visible(Animal, user_id))
        .order_by(Animal.position.asc().nulls_last(), Animal.created_at, Animal.id)
    )
    return list(db.scalars(stmt))


def charts_with_styles(
    db: Session, user_id: uuid.UUID
) -> list[tuple[ButcherChart, ButcheryStyle | None]]:
    stmt = (
        select(ButcherChart, ButcheryStyle)
        .outerjoin(ButcheryStyle, ButcherChart.style_id == ButcheryStyle.id)
        .where(visible(ButcherChart, user_id))
        .order_by(ButcheryStyle.position.asc().nulls_last(), ButcherChart.id)
    )
    return [(c, s) for c, s in db.execute(stmt)]


def chart_with_style(
    db: Session, user_id: uuid.UUID, chart_id: str
) -> tuple[ButcherChart, Animal, ButcheryStyle | None] | None:
    stmt = (
        select(ButcherChart, Animal, ButcheryStyle)
        .join(Animal, ButcherChart.animal_id == Animal.id)
        .outerjoin(ButcheryStyle, ButcherChart.style_id == ButcheryStyle.id)
        .where(ButcherChart.id == chart_id, visible(ButcherChart, user_id))
    )
    row = db.execute(stmt).first()
    return (row[0], row[1], row[2]) if row else None


def chart_cuts(db: Session, user_id: uuid.UUID, chart_id: str) -> list[Cut]:
    stmt = (
        select(Cut)
        .where(Cut.chart_id == chart_id, visible(Cut, user_id))
        .order_by(Cut.number, Cut.id)
    )
    return list(db.scalars(stmt))


def cut(db: Session, user_id: uuid.UUID, cut_id: str) -> Cut | None:
    return db.scalars(select(Cut).where(Cut.id == cut_id, visible(Cut, user_id))).first()


def synonyms(db: Session, cut_ids: list[str]) -> dict[str, dict[str, list[str]]]:
    result: dict[str, dict[str, list[str]]] = {}
    if not cut_ids:
        return result
    stmt = (
        select(CutSynonym)
        .where(CutSynonym.cut_id.in_(cut_ids))
        .order_by(CutSynonym.synonym, CutSynonym.cut_id)
    )
    for row in db.scalars(stmt):
        result.setdefault(row.cut_id, {"it": [], "en": []})[row.language].append(row.synonym)
    return result


def parts(db: Session, cut_ids: list[str]) -> dict[str, list[str]]:
    result: dict[str, list[str]] = {}
    if not cut_ids:
        return result
    part = Cut.__table__.alias("part")
    stmt = (
        select(CutPart.cut_id, CutPart.part_id)
        .join(part, part.c.id == CutPart.part_id)
        .where(CutPart.cut_id.in_(cut_ids))
        .order_by(part.c.number, part.c.id)
    )
    for cut_id, part_id in db.execute(stmt):
        result.setdefault(cut_id, []).append(part_id)
    return result
