import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session as DbSession

from low_and_slow_be.accounts.models import User
from low_and_slow_be.catalog.keys import name_key, search_key
from low_and_slow_be.cooks import identity
from low_and_slow_be.cooks.models import Cook, CookingSession, CookNumber

# "Punta di petto" (Point-end brisket) of the Italian beef butcher chart.
PUNTA_DI_PETTO = "beef-italian-7"
# "Brisket" of the American beef butcher chart.
BRISKET = "beef-american-6"


def make_session(
    db: DbSession, cook: Cook, day: date = date(2026, 11, 15), **values
) -> CookingSession:
    """Insert a cooking session of `cook`; `values` override any column."""
    now = datetime.now(UTC)
    fields = {
        "id": uuid.uuid4(),
        "cook_id": cook.id,
        "day": day,
        "weight_kg": None,
        "rating": None,
        "notes": None,
        "created_at": now,
        "updated_at": now,
        **values,
    }
    fields.setdefault("notes_search", search_key(fields["notes"] or ""))
    if fields["weight_kg"] is not None:
        fields["weight_kg"] = Decimal(str(fields["weight_kg"]))
    session = CookingSession(**fields)
    db.add(session)
    db.flush()
    return session


def make_cook(
    db: DbSession,
    user: User,
    cut_id: str = PUNTA_DI_PETTO,
    number: int | None = None,
    sessions: int = 1,
    **values,
) -> Cook:
    """Insert a cook with consistent derived columns; `values` override any column.

    The cook gets the next number of its cut unless `number` is given, and `sessions` sessions
    (default one, on 2026-11-15; more through `make_session`). Cooks of a user must differ in
    their identity: unless given, `cooking_time_min` is the cook's number, so that the cooks a
    test makes side by side stay distinct.
    """
    now = datetime.now(UTC)
    if number is None:
        number = identity.next_number(db, user.id, cut_id)
    else:
        db.execute(
            insert(CookNumber)
            .values(owner_id=user.id, cut_id=cut_id, last_number=number)
            .on_conflict_do_update(
                index_elements=["owner_id", "cut_id"],
                set_={"last_number": CookNumber.last_number},
                where=CookNumber.last_number < number,
            )
        )
    fields = {
        "id": uuid.uuid4(),
        "owner_id": user.id,
        "cut_id": cut_id,
        "number": number,
        "name": None,
        "method": "Smoker",
        "cooking_time_min": number,
        "notes": None,
        "favorite": False,
        "position": 1,
        "created_at": now,
        "updated_at": now,
        **values,
    }
    fields.setdefault("method_key", name_key(fields["method"]))
    fields.setdefault("name_search", search_key(fields["name"] or ""))
    fields.setdefault("method_search", search_key(fields["method"]))
    fields.setdefault("notes_search", search_key(fields["notes"] or ""))
    for key in ("cooking_temperature_c", "core_temperature_c"):
        if fields.get(key) is not None:
            fields[key] = Decimal(str(fields[key]))
    cook = Cook(**fields)
    db.add(cook)
    db.flush()
    for _ in range(sessions):
        make_session(db, cook)
    return cook
