import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy.orm import Session as DbSession

from low_and_slow_be.accounts.models import User
from low_and_slow_be.catalog.keys import name_key, search_key
from low_and_slow_be.cooks.models import Cook

# "Punta di petto" (Point-end brisket) of the Italian beef butcher chart.
PUNTA_DI_PETTO = "beef-italian-7"
# "Brisket" of the American beef butcher chart.
BRISKET = "beef-american-6"


def make_cook(db: DbSession, user: User, cut_id: str = PUNTA_DI_PETTO, **values) -> Cook:
    """Insert a cook with consistent derived columns; `values` override any column."""
    now = datetime.now(UTC)
    fields = {
        "id": uuid.uuid4(),
        "owner_id": user.id,
        "cut_id": cut_id,
        "name": None,
        "method": "Smoker",
        "notes": None,
        "favorite": False,
        "position": 1,
        "last_cooked": date(2026, 11, 15),
        "created_at": now,
        "updated_at": now,
        **values,
    }
    fields.setdefault("method_key", name_key(fields["method"]))
    fields.setdefault("name_search", search_key(fields["name"] or ""))
    fields.setdefault("method_search", search_key(fields["method"]))
    fields.setdefault("notes_search", search_key(fields["notes"] or ""))
    for key in ("cooking_temperature_c", "core_temperature_c", "weight_kg"):
        if fields.get(key) is not None:
            fields[key] = Decimal(str(fields[key]))
    cook = Cook(**fields)
    db.add(cook)
    db.flush()
    return cook
