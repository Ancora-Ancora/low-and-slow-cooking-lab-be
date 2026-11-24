import uuid
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import delete
from sqlalchemy.orm import Session

from low_and_slow_be.accounts.models import User
from low_and_slow_be.catalog import repository as catalog_repository
from low_and_slow_be.catalog import service as catalog_service
from low_and_slow_be.catalog.keys import name_key, search_key
from low_and_slow_be.catalog.schemas import has_control_char
from low_and_slow_be.cooks import models as m
from low_and_slow_be.cooks import repository, schemas
from low_and_slow_be.core.clock import utcnow
from low_and_slow_be.core.errors import Conflict, NotFound, Unprocessable

# Column scales (numeric(5,2), numeric(6,3)): values are rounded here, as PostgreSQL would on
# write, so the answer to a save equals what a later read returns.
_SCALES = {
    "cooking_temperature_c": Decimal("0.01"),
    "core_temperature_c": Decimal("0.01"),
    "weight_kg": Decimal("0.001"),
}
_DECIMAL_FIELDS = tuple(_SCALES)
_PLAIN_FIELDS = ("name", "cooking_time_min", "notes", "rating")


def _decimal(field: str, value: float | None) -> Decimal | None:
    if value is None:
        return None
    return Decimal(str(value)).quantize(_SCALES[field], rounding=ROUND_HALF_UP)


def _number(value: Decimal | None) -> float | None:
    return None if value is None else float(value)


def _responses(db: Session, user: User, rows: list[m.Cook]) -> list[schemas.Cook]:
    cuts = catalog_service.cut_details(db, user, [r.cut_id for r in rows])
    return [
        schemas.Cook(
            id=str(r.id),
            name=r.name,
            cut=cuts[r.cut_id],
            method=r.method,
            cooking_temperature_c=_number(r.cooking_temperature_c),
            cooking_time_min=r.cooking_time_min,
            core_temperature_c=_number(r.core_temperature_c),
            weight_kg=_number(r.weight_kg),
            notes=r.notes,
            rating=r.rating,
            favorite=r.favorite,
            last_cooked=r.last_cooked,
            created_at=r.created_at,
            updated_at=r.updated_at,
        )
        for r in rows
    ]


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


def _derive(db: Session, user: User, row: m.Cook, method: str) -> None:
    """Set the method (the user's existing spelling wins, D2) and the stored search keys."""
    key = name_key(method)
    row.method_key = key
    row.method = repository.method_spelling(db, user.id, key, row.id) or method
    row.name_search = search_key(row.name or "")
    row.method_search = search_key(row.method)
    row.notes_search = search_key(row.notes or "")


def create_cook(
    db: Session, user: User, body: schemas.CookCreate, today: date, now: datetime | None = None
) -> schemas.Cook:
    now = now or utcnow()
    _check_cut(db, user, body.cut_id)
    _check_day(body.last_cooked, today, "last_cooked")
    repository.lock_user(db, user.id)
    row = m.Cook(
        id=uuid.uuid4(),
        owner_id=user.id,
        cut_id=body.cut_id,
        name=body.name,
        cooking_time_min=body.cooking_time_min,
        notes=body.notes,
        rating=body.rating,
        favorite=False,
        position=repository.next_position(db, user.id),
        last_cooked=body.last_cooked,
        created_at=now,
        updated_at=now,
        **{f: _decimal(f, getattr(body, f)) for f in _DECIMAL_FIELDS},
    )
    _derive(db, user, row, body.method)
    db.add(row)
    db.flush()
    return _responses(db, user, [row])[0]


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


def get_cook(db: Session, user: User, cook_id: str) -> schemas.Cook:
    return _responses(db, user, [_own_cook(db, user, cook_id)])[0]


def update_cook(
    db: Session, user: User, cook_id: str, body: schemas.CookUpdate, now: datetime | None = None
) -> schemas.Cook:
    sent = body.model_fields_set
    if "favorite" in sent or "method" in sent:
        # The user lock first (the order set_order also takes: user, then cooks), so the
        # read below sees what another device may have just changed: the favorite flag,
        # or a cook giving the method its spelling (D2).
        repository.lock_user(db, user.id)
    # Locked read: a cook deleted meanwhile answers 404, not a failed UPDATE.
    row = _own_cook(db, user, cook_id, for_update=True)
    if "cut_id" in sent:
        _check_cut(db, user, body.cut_id)
        row.cut_id = body.cut_id
    for field in _PLAIN_FIELDS:
        if field in sent:
            setattr(row, field, getattr(body, field))
    for field in _DECIMAL_FIELDS:
        if field in sent:
            setattr(row, field, _decimal(field, getattr(body, field)))
    if "favorite" in sent and body.favorite != row.favorite:
        # Joining a group puts the cook last in it, among the cooks of the same flag.
        row.favorite = body.favorite
        row.position = repository.next_position(db, user.id)
    _derive(db, user, row, body.method if "method" in sent else row.method)
    row.updated_at = now or utcnow()
    db.flush()
    return _responses(db, user, [row])[0]


def cooked_again(
    db: Session,
    user: User,
    cook_id: str,
    body: schemas.CookedAgain,
    today: date,
    now: datetime | None = None,
) -> schemas.Cook:
    row = _own_cook(db, user, cook_id, for_update=True)
    _check_day(body.day, today, "day")
    sent = body.model_fields_set
    row.last_cooked = max(row.last_cooked, body.day)
    if "rating" in sent:
        row.rating = body.rating
    if "notes" in sent:
        row.notes = body.notes
        row.notes_search = search_key(row.notes or "")
    row.updated_at = now or utcnow()
    db.flush()
    return _responses(db, user, [row])[0]


def delete_cook(db: Session, user: User, cook_id: str) -> None:
    row = _own_cook(db, user, cook_id)
    db.execute(delete(m.Cook).where(m.Cook.id == row.id))
    db.expire_all()
