import uuid
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import delete
from sqlalchemy.orm import Session

from low_and_slow_be.accounts.models import User
from low_and_slow_be.catalog import repository as catalog_repository
from low_and_slow_be.catalog import service as catalog_service
from low_and_slow_be.catalog.keys import name_key, search_key
from low_and_slow_be.cooks import identity, repository, schemas
from low_and_slow_be.cooks import models as m
from low_and_slow_be.core.clock import utcnow
from low_and_slow_be.core.errors import Conflict, NotFound, Unprocessable
from low_and_slow_be.core.params import has_control_char

# Column scales (numeric(5,2), numeric(6,3)): values are rounded here, as PostgreSQL would on
# write, so the answer to a save equals what a later read returns.
_SCALES = {
    "cooking_temperature_c": Decimal("0.01"),
    "core_temperature_c": Decimal("0.01"),
    "weight_kg": Decimal("0.001"),
}
_DECIMAL_FIELDS = tuple(_SCALES)
_PLAIN_FIELDS = ("name", "notes")


def _decimal(field: str, value: float | None) -> Decimal | None:
    if value is None:
        return None
    return Decimal(str(value)).quantize(_SCALES[field], rounding=ROUND_HALF_UP)


def _number(value: Decimal | None) -> float | None:
    return None if value is None else float(value)


def _responses(db: Session, user: User, rows: list[m.Cook]) -> list[schemas.Cook]:
    cuts = catalog_service.cut_details(db, user, [r.cut_id for r in rows])
    totals = repository.session_aggregates(db, [r.id for r in rows])
    return [
        schemas.Cook(
            id=str(r.id),
            number=r.number,
            name=r.name,
            cut=cuts[r.cut_id],
            method=r.method,
            cooking_temperature_c=_number(r.cooking_temperature_c),
            core_temperature_c=_number(r.core_temperature_c),
            cooking_time_min=r.cooking_time_min,
            notes=r.notes,
            favorite=r.favorite,
            rating=totals[r.id].rating,
            last_cooked=totals[r.id].last_cooked,
            session_count=totals[r.id].session_count,
            created_at=r.created_at,
            updated_at=r.updated_at,
        )
        for r in rows
    ]


def _session_response(row: m.CookingSession) -> schemas.CookingSession:
    return schemas.CookingSession(
        id=str(row.id),
        day=row.day,
        weight_kg=_number(row.weight_kg),
        rating=row.rating,
        notes=row.notes,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _own_cook(db: Session, user: User, cook_id: str, for_update: bool = False) -> m.Cook:
    row = repository.visible_cook(db, user.id, cook_id, for_update)
    if row is None:
        raise NotFound("Cook not found")
    return row


def _check_cut(db: Session, user: User, cut_id: str) -> None:
    if catalog_repository.cut(db, user.id, cut_id) is None:
        raise Unprocessable("Cut not found", "cut_id")


def _check_day(day: date, today: date, field: str) -> None:
    """A cooking day may be at most one day ahead of the server's UTC date (users east of UTC)."""
    if day > today + timedelta(days=1):
        raise Unprocessable("Cooking day is in the future", field)


def record_cooking(
    db: Session, user: User, body: schemas.CookingCreate, today: date, now: datetime | None = None
) -> schemas.Recorded:
    now = now or utcnow()
    _check_cut(db, user, body.cut_id)
    _check_day(body.day, today, "day")
    recorded = identity.record_cooking(
        db,
        user,
        identity.Identity(
            cut_id=body.cut_id,
            method=body.method,
            cooking_temperature_c=_decimal("cooking_temperature_c", body.cooking_temperature_c),
            core_temperature_c=_decimal("core_temperature_c", body.core_temperature_c),
            cooking_time_min=body.cooking_time_min,
        ),
        identity.SessionValues(
            day=body.day,
            weight_kg=_decimal("weight_kg", body.weight_kg),
            rating=body.rating,
            notes=body.notes,
        ),
        now,
    )
    return schemas.Recorded(
        cook=_responses(db, user, [recorded.cook])[0],
        session=_session_response(recorded.session),
        new_cook=recorded.new_cook,
    )


def list_cooks(
    db: Session,
    user: User,
    order: schemas.CookListOrder,
    q: str | None = None,
    animal: str | None = None,
    method: str | None = None,
    cut: str | None = None,
) -> list[schemas.Cook]:
    skey = None
    if q is not None:
        skey = search_key(q)
        if not skey:
            return []
    if any(v is not None and has_control_char(v) for v in (animal, method, cut)):
        return []  # no id has one, and PostgreSQL rejects NUL
    method_key = name_key(method) if method is not None else None
    rows = repository.list_cooks(db, user.id, order, skey, animal, method_key, cut)
    return _responses(db, user, rows)


def facets(db: Session, user: User) -> schemas.CookFacets:
    """The animals and methods of the user's cooks, to offer as filters."""
    used = repository.cook_animal_ids(db, user.id)
    animals = [a for a in catalog_service.list_animals(db, user) if a.id in used]
    return schemas.CookFacets(
        animals=[schemas.AnimalRef.model_validate(a, from_attributes=True) for a in animals],
        methods=repository.method_spellings(db, user.id),
    )


def set_order(db: Session, user: User, ids: list[str]) -> None:
    """Store the custom order: favorites first, every cook of the user exactly once."""
    repository.lock_user(db, user.id)
    mine = {str(i) for i in repository.cook_ids(db, user.id)}
    try:
        ids = [str(uuid.UUID(i)) for i in ids]
    except ValueError:
        raise Conflict("The list of cooks changed; reload it") from None
    if len(set(ids)) != len(ids) or set(ids) != mine:
        raise Conflict("The list of cooks changed; reload it")
    favorites = {str(c.id) for c in repository.list_cooks(db, user.id, "custom") if c.favorite}
    flags = [i in favorites for i in ids]
    if flags != sorted(flags, reverse=True):
        raise Unprocessable("A favorite cannot come after a cook that is not", "ids")
    repository.set_positions(db, [uuid.UUID(i) for i in ids])
    db.expire_all()


def get_cook(db: Session, user: User, cook_id: str) -> schemas.CookDetail:
    row = _own_cook(db, user, cook_id)
    cook = _responses(db, user, [row])[0]
    sessions = repository.cook_sessions(db, row.id)
    return schemas.CookDetail(
        **cook.model_dump(), sessions=[_session_response(s) for s in sessions]
    )


_IDENTITY_FIELDS = frozenset(
    {"cut_id", "method", "cooking_temperature_c", "core_temperature_c", "cooking_time_min"}
)
_PARAMETERS = ("cooking_temperature_c", "core_temperature_c", "cooking_time_min")


def _edited_identity(row: m.Cook, body: schemas.CookUpdate) -> identity.Identity:
    """The identity `row` gets from the fields sent; 422 when a parameter would be missing."""
    sent = body.model_fields_set
    values = {
        "cooking_temperature_c": _decimal("cooking_temperature_c", body.cooking_temperature_c)
        if "cooking_temperature_c" in sent
        else row.cooking_temperature_c,
        "core_temperature_c": _decimal("core_temperature_c", body.core_temperature_c)
        if "core_temperature_c" in sent
        else row.core_temperature_c,
        "cooking_time_min": body.cooking_time_min
        if "cooking_time_min" in sent
        else row.cooking_time_min,
    }
    missing = [f for f in _PARAMETERS if values[f] is None]
    if missing:
        raise Unprocessable("The parameter is needed to change the cook's identity", *missing)
    return identity.Identity(
        cut_id=body.cut_id if "cut_id" in sent else row.cut_id,
        method=body.method if "method" in sent else row.method,
        **values,
    )


def update_cook(
    db: Session, user: User, cook_id: str, body: schemas.CookUpdate, now: datetime | None = None
) -> schemas.Cook:
    sent = body.model_fields_set
    now = now or utcnow()
    if "favorite" in sent or sent & _IDENTITY_FIELDS:
        # The user lock first (the order set_order also takes: user, then cooks), so the
        # read below sees what another device may have just changed: the favorite flag,
        # or a cook giving the method its spelling (D2).
        repository.lock_user(db, user.id)
    # Locked read: a cook deleted meanwhile answers 404, not a failed UPDATE.
    row = _own_cook(db, user, cook_id, for_update=True)
    if "cut_id" in sent:
        _check_cut(db, user, body.cut_id)
    edited = _edited_identity(row, body) if sent & _IDENTITY_FIELDS else None
    # The plain fields go first, so that a merge takes them along; a refused edit (409) undoes
    # them with the savepoint.
    with db.begin_nested():
        for field in _PLAIN_FIELDS:
            if field in sent:
                setattr(row, field, getattr(body, field))
        if "favorite" in sent and body.favorite != row.favorite:
            # Joining a group puts the cook last in it, among the cooks of the same flag.
            row.favorite = body.favorite
            row.position = repository.next_position(db, user.id)
        identity.derive(db, user, row, row.method)
        row.updated_at = now
        db.flush()
        if edited is not None:
            # Raises SameIdentity (409) when another cook of the user has the result and the
            # edit does not ask to merge; with `merge`, the answer is the other cook.
            row = identity.reidentify(db, user, row, edited, merge=body.merge, now=now)
    return _responses(db, user, [row])[0]


def delete_cook(db: Session, user: User, cook_id: str) -> None:
    repository.lock_user(db, user.id)
    row = _own_cook(db, user, cook_id)
    db.execute(delete(m.Cook).where(m.Cook.id == row.id))
    db.expire_all()


def _own_session(
    db: Session, user: User, cook_id: str, session_id: str, for_update: bool = False
) -> m.CookingSession:
    """The session, after the cook of the user it must belong to; 404 otherwise."""
    cook = _own_cook(db, user, cook_id)
    row = repository.cook_session(db, cook.id, session_id, for_update)
    if row is None:
        raise NotFound("Session not found")
    return row


def update_session(
    db: Session,
    user: User,
    cook_id: str,
    session_id: str,
    body: schemas.SessionUpdate,
    today: date,
    now: datetime | None = None,
) -> schemas.CookingSession:
    sent = body.model_fields_set
    now = now or utcnow()
    # Locked read: a session deleted meanwhile answers 404, not a failed UPDATE.
    row = _own_session(db, user, cook_id, session_id, for_update=True)
    if "day" in sent:
        _check_day(body.day, today, "day")
        row.day = body.day
    if "weight_kg" in sent:
        row.weight_kg = _decimal("weight_kg", body.weight_kg)
    if "rating" in sent:
        row.rating = body.rating
    if "notes" in sent:
        row.notes = body.notes
        row.notes_search = search_key(body.notes or "")
    row.updated_at = now
    db.flush()
    return _session_response(row)


def delete_session(
    db: Session, user: User, cook_id: str, session_id: str
) -> schemas.SessionDeleted:
    """Delete a session; the cook's last one takes the cook with it, in the same transaction."""
    # The user lock first, as record_cooking takes it: a cooking recorded meanwhile either
    # lands before the count below, or finds the cook gone and makes a new one.
    repository.lock_user(db, user.id)
    row = _own_session(db, user, cook_id, session_id, for_update=True)
    cook_id_ = row.cook_id
    if repository.session_count(db, cook_id_) > 1:
        db.delete(row)
        db.flush()
        return schemas.SessionDeleted(cook_deleted=False)
    db.execute(delete(m.Cook).where(m.Cook.id == cook_id_))
    db.expire_all()
    return schemas.SessionDeleted(cook_deleted=True)
