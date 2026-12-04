"""What makes a cook: its identity fields, and recording, re-identifying and merging by them.

A cook is the cut, the method (compared by `name_key`) and the three cooking parameters; a
missing parameter counts as a value. Cooking the same thing again adds a session to the
existing cook (D1). The database enforces it with `uq_cooks_identity`; this module is the only
place that finds a cook by identity, numbers a cook within its cut, and merges two cooks (the
SQL function `merge_cooks`).
"""

import uuid
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Uuid, cast, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from low_and_slow_be.accounts.models import User
from low_and_slow_be.catalog.keys import name_key, search_key
from low_and_slow_be.cooks import models as m
from low_and_slow_be.cooks import repository
from low_and_slow_be.core.errors import Conflict

IDENTITY_CONSTRAINT = "uq_cooks_identity"


@dataclass(frozen=True)
class Identity:
    """The fields that make a cook; the decimals are already quantized to their column scale."""

    cut_id: str
    method: str
    cooking_temperature_c: Decimal | None
    core_temperature_c: Decimal | None
    cooking_time_min: int | None


@dataclass(frozen=True)
class SessionValues:
    day: date
    weight_kg: Decimal | None
    rating: int | None
    notes: str | None


@dataclass(frozen=True)
class Recorded:
    cook: m.Cook
    session: m.CookingSession
    new_cook: bool


class SameIdentity(Conflict):
    """Another cook of the user already has the identity an edit would give this one."""

    def __init__(self, other: m.Cook) -> None:
        super().__init__(
            "Another cook already has these cut, method and parameters",
            same_cook_id=str(other.id),
            same_cook_number=other.number,
        )


def next_number(db: Session, owner_id: uuid.UUID, cut_id: str) -> int:
    """The next cook number of `cut_id` for the user; never handed out twice.

    Taken inside the transaction that inserts the cook, so a rollback gives it back.
    """
    stmt = (
        insert(m.CookNumber)
        .values(owner_id=owner_id, cut_id=cut_id, last_number=1)
        .on_conflict_do_update(
            index_elements=["owner_id", "cut_id"],
            set_={"last_number": m.CookNumber.last_number + 1},
        )
        .returning(m.CookNumber.last_number)
    )
    return db.execute(stmt).scalar_one()


def derive(db: Session, user: User, row: m.Cook, method: str) -> None:
    """Set the method (the user's existing spelling wins, D2) and the stored search keys."""
    key = name_key(method)
    row.method_key = key
    row.method = repository.method_spelling(db, user.id, key, row.id) or method
    row.name_search = search_key(row.name or "")
    row.method_search = search_key(row.method)
    row.notes_search = search_key(row.notes or "")


def _find_cook(
    db: Session, owner_id: uuid.UUID, identity: Identity, exclude_id: uuid.UUID | None = None
) -> m.Cook | None:
    stmt = select(m.Cook).where(
        m.Cook.owner_id == owner_id,
        m.Cook.cut_id == identity.cut_id,
        m.Cook.method_key == name_key(identity.method),
        m.Cook.cooking_temperature_c.is_not_distinct_from(identity.cooking_temperature_c),
        m.Cook.core_temperature_c.is_not_distinct_from(identity.core_temperature_c),
        m.Cook.cooking_time_min.is_not_distinct_from(identity.cooking_time_min),
    )
    if exclude_id is not None:
        stmt = stmt.where(m.Cook.id != exclude_id)
    return db.scalars(stmt.order_by(m.Cook.created_at, m.Cook.id).limit(1)).first()


def _is_identity_clash(error: IntegrityError) -> bool:
    diag = getattr(error.orig, "diag", None)
    return getattr(diag, "constraint_name", None) == IDENTITY_CONSTRAINT


def _new_cook(db: Session, user: User, identity: Identity, now: datetime) -> m.Cook:
    cook = m.Cook(
        id=uuid.uuid4(),
        owner_id=user.id,
        cut_id=identity.cut_id,
        number=next_number(db, user.id, identity.cut_id),
        name=None,
        notes=None,
        favorite=False,
        position=repository.next_position(db, user.id),
        cooking_temperature_c=identity.cooking_temperature_c,
        core_temperature_c=identity.core_temperature_c,
        cooking_time_min=identity.cooking_time_min,
        created_at=now,
        updated_at=now,
    )
    derive(db, user, cook, identity.method)
    db.add(cook)
    db.flush()
    return cook


def _add_session(db: Session, cook: m.Cook, values: SessionValues, now: datetime):
    session = m.CookingSession(
        id=uuid.uuid4(),
        cook_id=cook.id,
        day=values.day,
        weight_kg=values.weight_kg,
        rating=values.rating,
        notes=values.notes,
        notes_search=search_key(values.notes or ""),
        created_at=now,
        updated_at=now,
    )
    db.add(session)
    db.flush()
    return session


def record_cooking(
    db: Session, user: User, identity: Identity, session: SessionValues, now: datetime
) -> Recorded:
    """Add a session to the user's cook with this identity, creating the cook when none exists."""
    repository.lock_user(db, user.id)
    cook = _find_cook(db, user.id, identity)
    new_cook = cook is None
    if cook is None:
        try:
            # A savepoint: when another writer got there first, only this insert (and the
            # number it took) is undone.
            with db.begin_nested():
                cook = _new_cook(db, user, identity, now)
        except IntegrityError as error:
            if not _is_identity_clash(error):
                raise
            cook = _find_cook(db, user.id, identity)
            if cook is None:
                raise
            new_cook = False
    return Recorded(cook, _add_session(db, cook, session, now), new_cook)


def reidentify(
    db: Session, user: User, cook: m.Cook, identity: Identity, *, merge: bool, now: datetime
) -> m.Cook:
    """Give `cook` another identity; returns the cook that holds it afterwards.

    When another cook of the user already has it, this raises `SameIdentity`, or with `merge`
    moves the sessions of `cook` to that cook (`merge_cooks`) and returns it. Moving to another
    cut numbers the cook anew within that cut.
    """
    repository.lock_user(db, user.id)
    other = _find_cook(db, user.id, identity, exclude_id=cook.id)
    if other is not None:
        if not merge:
            raise SameIdentity(other)
        db.execute(select(func.merge_cooks(other.id, cook.id)))
        # The SQL function moved the sessions and deleted `cook`: drop what the identity map
        # still holds of them.
        db.expire_all()
        return other
    if identity.cut_id != cook.cut_id:
        # The number first: next_number autoflushes, and the cook must not sit in the new
        # cut under its old number.
        number = next_number(db, user.id, identity.cut_id)
        cook.cut_id = identity.cut_id
        cook.number = number
    cook.cooking_temperature_c = identity.cooking_temperature_c
    cook.core_temperature_c = identity.core_temperature_c
    cook.cooking_time_min = identity.cooking_time_min
    derive(db, user, cook, identity.method)
    cook.updated_at = now
    db.flush()
    return cook


def consolidate(db: Session, owner_id: uuid.UUID | None = None) -> int:
    """Merge the cooks that share an identity (all users, or one); returns the merges made."""
    merges = db.scalar(select(func.consolidate_cooks(cast(owner_id, Uuid))))
    db.expire_all()
    return merges or 0
