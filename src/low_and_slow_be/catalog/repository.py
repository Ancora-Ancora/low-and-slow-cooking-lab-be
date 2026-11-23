import unicodedata
import uuid
from typing import Any

from sqlalchemy import ColumnElement, exists, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from low_and_slow_be.catalog.models import (
    Animal,
    ButcherChart,
    ButcheryStyle,
    CustomCutCounter,
    Cut,
    CutPart,
    CutSynonym,
    NameKey,
)


def visible(model: Any, user_id: uuid.UUID) -> ColumnElement[bool]:
    """Rows of the catalog (no owner) and the user's own additions."""
    return or_(model.owner_id.is_(None), model.owner_id == user_id)


def _possible_id(row_id: str) -> bool:
    """False for a string that cannot be a stored id (too long, or with a control character such
    as NUL, which PostgreSQL rejects): such a lookup finds nothing without querying."""
    return len(row_id) <= 64 and not any(unicodedata.category(c) == "Cc" for c in row_id)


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
    if not _possible_id(chart_id):
        return None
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
    if not _possible_id(cut_id):
        return None
    return db.scalars(select(Cut).where(Cut.id == cut_id, visible(Cut, user_id))).first()


def animal(db: Session, user_id: uuid.UUID, animal_id: str) -> Animal | None:
    if not _possible_id(animal_id):
        return None
    return db.scalars(
        select(Animal).where(Animal.id == animal_id, visible(Animal, user_id))
    ).first()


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


def find_duplicate_animal(
    db: Session, user_id: uuid.UUID, key: str, exclude_id: str | None = None
) -> str | None:
    """Id of a visible animal with a name or synonym whose `name_key` is `key`; catalog first."""
    stmt = select(NameKey.animal_id).where(
        NameKey.animal_id.is_not(None), NameKey.name_key == key, visible(NameKey, user_id)
    )
    if exclude_id is not None:
        stmt = stmt.where(NameKey.animal_id != exclude_id)
    stmt = stmt.join(Animal, Animal.id == NameKey.animal_id)
    return db.scalars(
        stmt.order_by(
            NameKey.owner_id.is_not(None), Animal.position.asc().nulls_last(), NameKey.animal_id
        ).limit(1)
    ).first()


def find_duplicate_cut(
    db: Session, user_id: uuid.UUID, chart_id: str, key: str, exclude_id: str | None = None
) -> str | None:
    """Id of a visible cut of `chart_id` whose `name_key` is `key`; catalog first."""
    stmt = select(NameKey.cut_id).where(
        NameKey.cut_id.is_not(None),
        NameKey.chart_id == chart_id,
        NameKey.name_key == key,
        visible(NameKey, user_id),
    )
    if exclude_id is not None:
        stmt = stmt.where(NameKey.cut_id != exclude_id)
    stmt = stmt.join(Cut, Cut.id == NameKey.cut_id)
    return db.scalars(
        stmt.order_by(NameKey.owner_id.is_not(None), Cut.number, NameKey.cut_id).limit(1)
    ).first()


def next_cut_number(db: Session, chart_id: str, user_id: uuid.UUID) -> int:
    """The next custom cut number of `chart_id` for the user; never hands one out twice.

    The first add seeds the counter with the chart's highest catalog number. The upsert
    locks the counter row, so concurrent adds by the same user wait for each other.
    """
    catalog_max = (
        select(func.coalesce(func.max(Cut.number), 0))
        .where(Cut.chart_id == chart_id, Cut.owner_id.is_(None))
        .scalar_subquery()
    )
    stmt = (
        insert(CustomCutCounter)
        .values(chart_id=chart_id, owner_id=user_id, last_number=catalog_max + 1)
        .on_conflict_do_update(
            index_elements=[CustomCutCounter.chart_id, CustomCutCounter.owner_id],
            set_={"last_number": CustomCutCounter.last_number + 1},
        )
        .returning(CustomCutCounter.last_number)
    )
    return db.execute(stmt).scalar_one()


SEARCH_LIMIT = 20


def like_pattern(text: str) -> str:
    """A contains-pattern for `text` with LIKE wildcards escaped (escape character: backslash)."""
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def search_animals(db: Session, user_id: uuid.UUID, skey: str) -> list[Animal]:
    """Visible animals with a matching name key, catalog order then name (custom last)."""
    match = exists().where(
        NameKey.animal_id == Animal.id,
        visible(NameKey, user_id),
        NameKey.search_key.like(like_pattern(skey), escape="\\"),
    )
    stmt = (
        select(Animal)
        .where(visible(Animal, user_id), match)
        .order_by(Animal.position.asc().nulls_last(), Animal.name_it, Animal.id)
        .limit(SEARCH_LIMIT)
    )
    return list(db.scalars(stmt))


def search_cuts(db: Session, user_id: uuid.UUID, skey: str) -> list[Cut]:
    """Visible cuts with a matching name key: by animal, chart, number."""
    match = exists().where(
        NameKey.cut_id == Cut.id,
        visible(NameKey, user_id),
        NameKey.search_key.like(like_pattern(skey), escape="\\"),
    )
    stmt = (
        select(Cut)
        .join(ButcherChart, Cut.chart_id == ButcherChart.id)
        .join(Animal, ButcherChart.animal_id == Animal.id)
        .where(visible(Cut, user_id), visible(ButcherChart, user_id), visible(Animal, user_id))
        .where(match)
        .order_by(
            Animal.position.asc().nulls_last(),
            Animal.created_at,
            Animal.id,
            Cut.chart_id,
            Cut.number,
            Cut.id,
        )
        .limit(SEARCH_LIMIT)
    )
    return list(db.scalars(stmt))


def has_exact_name(db: Session, user_id: uuid.UUID, key: str) -> bool:
    """Whether any visible name or synonym has the duplicate-rule key `key`."""
    return db.scalar(select(exists().where(NameKey.name_key == key, visible(NameKey, user_id))))


def cuts_by_id(db: Session, user_id: uuid.UUID, cut_ids: list[str]) -> dict[str, Cut]:
    """The visible cuts among `cut_ids`, in one query."""
    ids = [i for i in set(cut_ids) if _possible_id(i)]
    if not ids:
        return {}
    stmt = select(Cut).where(Cut.id.in_(ids), visible(Cut, user_id))
    return {row.id: row for row in db.scalars(stmt)}


def charts_by_id(
    db: Session, user_id: uuid.UUID, chart_ids: list[str]
) -> dict[str, tuple[ButcherChart, Animal, ButcheryStyle | None]]:
    """The visible charts among `chart_ids` with their animal and style, in one query."""
    if not chart_ids:
        return {}
    stmt = (
        select(ButcherChart, Animal, ButcheryStyle)
        .join(Animal, ButcherChart.animal_id == Animal.id)
        .outerjoin(ButcheryStyle, ButcherChart.style_id == ButcheryStyle.id)
        .where(ButcherChart.id.in_(set(chart_ids)), visible(ButcherChart, user_id))
    )
    return {chart.id: (chart, animal, style) for chart, animal, style in db.execute(stmt)}


def cut_ids_of_animal(db: Session, animal_id: str) -> list[str]:
    """The ids of every cut in the animal's charts."""
    stmt = select(Cut.id).join(ButcherChart).where(ButcherChart.animal_id == animal_id)
    return list(db.scalars(stmt))
