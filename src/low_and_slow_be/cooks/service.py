import uuid
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import delete, select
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
    latest = repository.latest_sessions(db, [r.id for r in rows])
    return [
        schemas.Cook(
            id=str(r.id),
            name=r.name,
            cut=cuts[r.cut_id],
            method=r.method,
            cooking_temperature_c=_number(r.cooking_temperature_c),
            cooking_time_min=r.cooking_time_min,
            core_temperature_c=_number(r.core_temperature_c),
            weight_kg=_number(latest[r.id].weight_kg),
            notes=r.notes,
            rating=latest[r.id].rating,
            favorite=r.favorite,
            last_cooked=latest[r.id].day,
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


def create_cook(
    db: Session, user: User, body: schemas.CookCreate, today: date, now: datetime | None = None
) -> schemas.Cook:
    now = now or utcnow()
    _check_cut(db, user, body.cut_id)
    _check_day(body.last_cooked, today, "last_cooked")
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
            day=body.last_cooked,
            weight_kg=_decimal("weight_kg", body.weight_kg),
            rating=body.rating,
            notes=body.notes,
        ),
        now,
    )
    if recorded.new_cook:
        # Until the new endpoints (349.2.3): the cook's name, and its notes as before.
        recorded.cook.name = body.name
        recorded.cook.notes = body.notes
        identity.derive(db, user, recorded.cook, recorded.cook.method)
        db.flush()
    return _responses(db, user, [recorded.cook])[0]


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


_IDENTITY_FIELDS = frozenset(
    {"cut_id", "method", "cooking_temperature_c", "core_temperature_c", "cooking_time_min"}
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
    if sent & _IDENTITY_FIELDS:
        # Raises SameIdentity (409) when another cook of the user already has the result.
        identity.reidentify(
            db,
            user,
            row,
            identity.Identity(
                cut_id=body.cut_id if "cut_id" in sent else row.cut_id,
                method=body.method if "method" in sent else row.method,
                cooking_temperature_c=(
                    _decimal("cooking_temperature_c", body.cooking_temperature_c)
                    if "cooking_temperature_c" in sent
                    else row.cooking_temperature_c
                ),
                core_temperature_c=(
                    _decimal("core_temperature_c", body.core_temperature_c)
                    if "core_temperature_c" in sent
                    else row.core_temperature_c
                ),
                cooking_time_min=(
                    body.cooking_time_min if "cooking_time_min" in sent else row.cooking_time_min
                ),
            ),
            merge=False,
            now=now,
        )
    for field in _PLAIN_FIELDS:
        if field in sent:
            setattr(row, field, getattr(body, field))
    if sent & {"weight_kg", "rating"}:
        # Until the sessions get their own endpoints (349.2.3): the latest session.
        latest = repository.latest_sessions(db, [row.id])[row.id]
        if "weight_kg" in sent:
            latest.weight_kg = _decimal("weight_kg", body.weight_kg)
        if "rating" in sent:
            latest.rating = body.rating
        latest.updated_at = now
    if "favorite" in sent and body.favorite != row.favorite:
        # Joining a group puts the cook last in it, among the cooks of the same flag.
        row.favorite = body.favorite
        row.position = repository.next_position(db, user.id)
    identity.derive(db, user, row, row.method)
    row.updated_at = now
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
    now = now or utcnow()
    row = _own_cook(db, user, cook_id, for_update=True)
    _check_day(body.day, today, "day")
    sent = body.model_fields_set
    # Until the sessions get their own endpoints (349.2.3): a session on that day. A session
    # already on that day is updated, only in the fields sent. A rating not sent is carried over
    # from the latest session only into a new session that becomes the latest one.
    latest = repository.latest_sessions(db, [row.id])[row.id]
    same_day = db.scalars(
        select(m.CookingSession).where(
            m.CookingSession.cook_id == row.id, m.CookingSession.day == body.day
        )
    ).first()
    if same_day is not None:
        if "rating" in sent:
            same_day.rating = body.rating
            same_day.updated_at = now
    else:
        if "rating" in sent:
            rating = body.rating
        else:
            rating = latest.rating if body.day >= latest.day else None
        db.add(
            m.CookingSession(
                id=uuid.uuid4(),
                cook_id=row.id,
                day=body.day,
                rating=rating,
                created_at=now,
                updated_at=now,
            )
        )
    if "notes" in sent:
        row.notes = body.notes
        row.notes_search = search_key(row.notes or "")
    row.updated_at = now
    db.flush()
    return _responses(db, user, [row])[0]


def delete_cook(db: Session, user: User, cook_id: str) -> None:
    row = _own_cook(db, user, cook_id)
    db.execute(delete(m.Cook).where(m.Cook.id == row.id))
    db.expire_all()
