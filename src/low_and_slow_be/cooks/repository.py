import uuid
from dataclasses import dataclass
from datetime import date

from sqlalchemy import exists, func, or_, select, update
from sqlalchemy.dialects.postgresql import aggregate_order_by
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from low_and_slow_be.accounts.models import User
from low_and_slow_be.catalog.models import ButcherChart, Cut, NameKey
from low_and_slow_be.catalog.repository import like_pattern, visible
from low_and_slow_be.cooks.models import Cook, CookingSession

_CUSTOM_ORDER = (Cook.favorite.desc(), Cook.position, Cook.created_at, Cook.id)
# The latest session of a cook: its day, then when it was written.
_LATEST_SESSION = (
    CookingSession.day.desc(),
    CookingSession.created_at.desc(),
    CookingSession.id.desc(),
)


# What each cook's sessions add up to: the one definition behind the response fields and
# the rating and last-cooked orders.
_TOTALS = (
    select(
        CookingSession.cook_id.label("cook_id"),
        func.avg(CookingSession.rating).label("rating"),
        func.max(CookingSession.day).label("last_cooked"),
        func.count().label("session_count"),
    )
    .group_by(CookingSession.cook_id)
    .subquery("session_totals")
)


def _order_clauses(order: str) -> tuple[ColumnElement, ...]:
    if order == "last_cooked":
        return (_TOTALS.c.last_cooked.desc().nulls_last(), *_CUSTOM_ORDER)
    if order == "rating":
        return (_TOTALS.c.rating.desc().nulls_last(), *_CUSTOM_ORDER)
    return _CUSTOM_ORDER


def cook_sessions(db: Session, cook_id: uuid.UUID) -> list[CookingSession]:
    """The cook's sessions, latest first."""
    stmt = select(CookingSession).where(CookingSession.cook_id == cook_id)
    return list(db.scalars(stmt.order_by(*_LATEST_SESSION)))


def cook_session(
    db: Session, cook_id: uuid.UUID, session_id: str, for_update: bool = False
) -> CookingSession | None:
    """The session of this cook, or None for an unknown, malformed or another cook's id."""
    try:
        session_uuid = uuid.UUID(session_id)
    except ValueError:
        return None
    stmt = select(CookingSession).where(
        CookingSession.id == session_uuid, CookingSession.cook_id == cook_id
    )
    if for_update:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    return db.scalars(stmt).first()


def session_count(db: Session, cook_id: uuid.UUID) -> int:
    stmt = select(func.count()).where(CookingSession.cook_id == cook_id)
    return db.scalar(stmt) or 0


@dataclass(frozen=True)
class SessionAggregate:
    """What a cook's sessions add up to: average of the rated ones, latest day, count."""

    rating: float | None
    last_cooked: date
    session_count: int


def session_aggregates(db: Session, cook_ids: list[uuid.UUID]) -> dict[uuid.UUID, SessionAggregate]:
    """The aggregate of each of these cooks (every cook has at least one session)."""
    stmt = select(_TOTALS).where(_TOTALS.c.cook_id.in_(cook_ids))
    return {
        cook_id: SessionAggregate(None if avg is None else float(avg), last, count)
        for cook_id, avg, last, count in db.execute(stmt)
    }


def visible_cook(
    db: Session, user_id: uuid.UUID, cook_id: str, for_update: bool = False
) -> Cook | None:
    """The user's cook, or None for another user's, an unknown or a malformed id.

    `for_update` locks the row and reloads it: a write waits for a concurrent one, and
    finds no cook once a concurrent delete has committed.
    """
    try:
        cook_uuid = uuid.UUID(cook_id)
    except ValueError:
        return None
    stmt = select(Cook).where(Cook.id == cook_uuid, Cook.owner_id == user_id)
    if for_update:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    return db.scalars(stmt).first()


def lock_user(db: Session, user_id: uuid.UUID) -> None:
    """Serialise the writes that take or rewrite this user's positions."""
    db.execute(select(User.id).where(User.id == user_id).with_for_update())


def next_position(db: Session, user_id: uuid.UUID) -> int:
    top = db.scalar(select(func.max(Cook.position)).where(Cook.owner_id == user_id))
    return (top or 0) + 1


def method_spelling(
    db: Session, user_id: uuid.UUID, method_key: str, exclude_id: uuid.UUID | None
) -> str | None:
    """The spelling the user's other cooks give this method, oldest first."""
    stmt = select(Cook.method).where(Cook.owner_id == user_id, Cook.method_key == method_key)
    if exclude_id is not None:
        stmt = stmt.where(Cook.id != exclude_id)
    return db.scalars(stmt.order_by(Cook.created_at, Cook.id).limit(1)).first()


def search_filter(user_id: uuid.UUID, skey: str) -> ColumnElement[bool]:
    """Cooks whose name, method, notes, a session's notes, cut or animal names contain `skey`."""
    pattern = like_pattern(skey)
    chart_animal = (
        select(ButcherChart.animal_id)
        .join(Cut, Cut.chart_id == ButcherChart.id)
        .where(Cut.id == Cook.cut_id)
        .correlate(Cook)
        .scalar_subquery()
    )
    catalog_match = exists().where(
        NameKey.search_key.like(pattern, escape="\\"),
        visible(NameKey, user_id),
        or_(NameKey.cut_id == Cook.cut_id, NameKey.animal_id == chart_animal),
    )
    session_match = exists().where(
        CookingSession.cook_id == Cook.id,
        CookingSession.notes_search.like(pattern, escape="\\"),
    )
    return or_(
        Cook.name_search.like(pattern, escape="\\"),
        Cook.method_search.like(pattern, escape="\\"),
        Cook.notes_search.like(pattern, escape="\\"),
        session_match,
        catalog_match,
    )


def list_cooks(
    db: Session,
    user_id: uuid.UUID,
    order: str,
    skey: str | None = None,
    animal: str | None = None,
    method_key: str | None = None,
    cut: str | None = None,
) -> list[Cook]:
    stmt = select(Cook).where(Cook.owner_id == user_id)
    if order != "custom":
        stmt = stmt.outerjoin(_TOTALS, _TOTALS.c.cook_id == Cook.id)
    if skey is not None:
        stmt = stmt.where(search_filter(user_id, skey))
    if animal is not None:
        in_animal = select(Cut.id).join(ButcherChart).where(ButcherChart.animal_id == animal)
        stmt = stmt.where(Cook.cut_id.in_(in_animal))
    if method_key is not None:
        stmt = stmt.where(Cook.method_key == method_key)
    if cut is not None:
        stmt = stmt.where(Cook.cut_id == cut)
    return list(db.scalars(stmt.order_by(*_order_clauses(order))))


def cook_animal_ids(db: Session, user_id: uuid.UUID) -> set[str]:
    """The ids of the animals the user's cooks are made of."""
    stmt = (
        select(ButcherChart.animal_id)
        .join(Cut, Cut.chart_id == ButcherChart.id)
        .join(Cook, Cook.cut_id == Cut.id)
        .where(Cook.owner_id == user_id)
        .distinct()
    )
    return set(db.scalars(stmt))


def method_spellings(db: Session, user_id: uuid.UUID) -> list[str]:
    """One spelling (the oldest) per method key: most used first, then by key."""
    spelling = func.array_agg(aggregate_order_by(Cook.method, Cook.created_at, Cook.id))[1]
    stmt = (
        select(spelling)
        .where(Cook.owner_id == user_id)
        .group_by(Cook.method_key)
        .order_by(func.count().desc(), Cook.method_key)
    )
    return list(db.scalars(stmt))


def cook_ids(db: Session, user_id: uuid.UUID) -> list[uuid.UUID]:
    return list(db.scalars(select(Cook.id).where(Cook.owner_id == user_id)))


def count_for_cuts(db: Session, user_id: uuid.UUID, cut_ids: list[str]) -> int:
    """How many of the user's cooks are made of any of these cuts."""
    stmt = select(func.count()).where(Cook.owner_id == user_id, Cook.cut_id.in_(cut_ids))
    return db.scalar(stmt) or 0


def set_positions(db: Session, ids: list[uuid.UUID]) -> None:
    """Give each cook its 1-based place in `ids` as its position."""
    for position, cook_id in enumerate(ids, start=1):
        db.execute(update(Cook).where(Cook.id == cook_id).values(position=position))
