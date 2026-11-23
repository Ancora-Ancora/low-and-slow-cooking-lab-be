import uuid
from datetime import UTC, datetime

from accounts_factory import make_session, make_user
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as DbSession

from low_and_slow_be.accounts.models import User
from low_and_slow_be.catalog.models import Animal, ButcherChart, Cut


def signed_in(client: TestClient, db: DbSession, subject: str) -> User:
    """Create a user with a live session and make `client` send its cookie."""
    now = datetime.now(UTC)
    user = make_user(db, now=now, subject=subject)
    token = make_session(db, user, last_used_at=now)
    # The cookie is Secure and the test server is plain http: send it as a header.
    client.headers["Cookie"] = f"lsl_session={token}"
    return user


def add_custom_animal(db: DbSession, user: User, name: str) -> Animal:
    """Insert a custom animal and its single chart (no style)."""
    animal_id = str(uuid.uuid4())
    animal = Animal(
        id=animal_id,
        owner_id=user.id,
        name_it=name,
        name_en=name,
        position=None,
        created_at=datetime.now(UTC),
    )
    db.add(animal)
    db.flush()
    db.add(ButcherChart(id=animal_id, animal_id=animal_id, style_id=None, owner_id=user.id))
    db.flush()
    return animal


def add_custom_cut(db: DbSession, user: User, animal: Animal, name: str, number: int = 1) -> Cut:
    """Insert a custom cut in the single chart of a custom `animal`."""
    cut = Cut(
        id=str(uuid.uuid4()),
        chart_id=animal.id,
        owner_id=user.id,
        number=number,
        name_it=name,
        name_en=name,
        has_area=False,
        created_at=datetime.now(UTC),
    )
    db.add(cut)
    db.flush()
    return cut
