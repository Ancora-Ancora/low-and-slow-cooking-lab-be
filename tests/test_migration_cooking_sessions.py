"""The revision that turns cooks into cooks with cooking sessions."""

import uuid
from collections.abc import Iterator
from datetime import date
from decimal import Decimal

import pytest
from alembic import command
from alembic.config import Config
from conftest import alembic_config
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import IntegrityError

BEFORE = "1a40a1a60abf"
BRISKET = "beef-american-6"
PUNTA_DI_PETTO = "beef-italian-7"


@pytest.fixture
def old_schema(db_engine: Engine) -> Iterator[tuple[Connection, Config, uuid.UUID]]:
    """A connection on the schema before the revision, with one user; rolled back after."""
    with db_engine.connect() as conn:
        outer = conn.begin()
        config = alembic_config(conn)
        command.downgrade(config, BEFORE)
        user = uuid.uuid4()
        conn.execute(
            text(
                "INSERT INTO users (id, issuer, subject, display_name, created_at,"
                " last_sign_in_at) VALUES (:id, 'http://issuer.test', :sub, 'Matteo', now(), now())"
            ),
            {"id": user, "sub": str(user)},
        )
        try:
            yield conn, config, user
        finally:
            outer.rollback()


def add_cook(conn: Connection, user: uuid.UUID, **values) -> uuid.UUID:
    """Insert a cook in the old schema; `values` override any column."""
    fields = {
        "id": uuid.uuid4(),
        "owner_id": user,
        "cut_id": PUNTA_DI_PETTO,
        "name": None,
        "method": "Smoker",
        "cooking_temperature_c": 110,
        "core_temperature_c": 93,
        "cooking_time_min": 720,
        "weight_kg": None,
        "notes": None,
        "rating": None,
        "favorite": False,
        "position": 1,
        "last_cooked": date(2026, 11, 15),
        "created_at": "2026-11-01T10:00:00+00",
        **values,
    }
    fields.setdefault("method_key", fields["method"].strip().lower())
    fields.setdefault("name_search", (fields["name"] or "").lower())
    fields.setdefault("method_search", fields["method"].strip().lower())
    fields.setdefault("notes_search", (fields["notes"] or "").lower())
    fields["updated_at"] = fields["created_at"]
    columns = ", ".join(fields)
    params = ", ".join(f":{key}" for key in fields)
    conn.execute(text(f"INSERT INTO cooks ({columns}) VALUES ({params})"), fields)
    return fields["id"]


def upgrade(conn: Connection, config: Config) -> None:
    command.upgrade(config, "head")


def cooks(conn: Connection):
    return conn.execute(text("SELECT * FROM cooks ORDER BY number")).mappings().all()


def sessions(conn: Connection, cook_id: uuid.UUID):
    return (
        conn.execute(
            text("SELECT * FROM cooking_sessions WHERE cook_id = :c ORDER BY day"),
            {"c": cook_id},
        )
        .mappings()
        .all()
    )


def test_cook_becomes_cook_with_one_session(old_schema):
    conn, config, user = old_schema
    cook_id = add_cook(
        conn,
        user,
        cut_id=BRISKET,
        last_cooked=date(2026, 11, 15),
        weight_kg=5,
        rating=4,
        notes="Rub",
    )
    upgrade(conn, config)
    (cook,) = cooks(conn)
    assert cook["id"] == cook_id
    assert cook["number"] == 1
    assert cook["notes"] == "Rub"
    (session,) = sessions(conn, cook_id)
    assert session["day"] == date(2026, 11, 15)
    assert session["weight_kg"] == Decimal("5.000")
    assert session["rating"] == 4
    assert session["notes"] is None
    assert session["notes_search"] == ""


def test_equal_cooks_are_merged(old_schema):
    conn, config, user = old_schema
    add_cook(
        conn,
        user,
        method="Smoker",
        last_cooked=date(2026, 9, 1),
        created_at="2026-09-01T10:00:00+00",
    )
    add_cook(
        conn,
        user,
        method="smoker ",
        last_cooked=date(2026, 10, 1),
        created_at="2026-10-01T10:00:00+00",
    )
    upgrade(conn, config)
    (cook,) = cooks(conn)
    assert len(sessions(conn, cook["id"])) == 2


def test_merged_values(old_schema):
    conn, config, user = old_schema
    target = add_cook(
        conn,
        user,
        name=None,
        notes="Dry",
        last_cooked=date(2026, 9, 14),
        position=2,
        created_at="2026-09-14T10:00:00+00",
    )
    add_cook(
        conn,
        user,
        name="Weekend ribs",
        notes="Rub",
        favorite=True,
        last_cooked=date(2026, 11, 28),
        position=1,
        created_at="2026-11-28T10:00:00+00",
    )
    upgrade(conn, config)
    (cook,) = cooks(conn)
    assert cook["id"] == target
    assert cook["favorite"] is True
    assert cook["name"] == "Weekend ribs"
    assert cook["position"] == 1
    assert cook["notes"] == "Rub\n\nDry"
    assert len(sessions(conn, target)) == 2


def test_missing_parameter_stays_valid(old_schema):
    conn, config, user = old_schema
    cook_id = add_cook(conn, user, core_temperature_c=None)
    upgrade(conn, config)
    (cook,) = cooks(conn)
    assert cook["core_temperature_c"] is None
    assert len(sessions(conn, cook_id)) == 1


def test_numbers_by_first_session_day(old_schema):
    conn, config, user = old_schema
    first = add_cook(conn, user, cooking_time_min=100, last_cooked=date(2026, 11, 20))
    second = add_cook(conn, user, cooking_time_min=200, last_cooked=date(2026, 10, 1))
    third = add_cook(conn, user, cooking_time_min=300, last_cooked=date(2026, 11, 1))
    upgrade(conn, config)
    numbers = {c["id"]: c["number"] for c in cooks(conn)}
    assert numbers == {first: 3, second: 1, third: 2}
    last = conn.execute(
        text("SELECT last_number FROM cook_numbers WHERE owner_id = :o AND cut_id = :c"),
        {"o": user, "c": PUNTA_DI_PETTO},
    ).scalar_one()
    assert last == 3


def test_identity_constraint_rejects_twins(old_schema):
    conn, config, user = old_schema
    add_cook(conn, user, core_temperature_c=None)
    upgrade(conn, config)
    twin = {
        "id": uuid.uuid4(),
        "owner": user,
        "cut": PUNTA_DI_PETTO,
    }
    with pytest.raises(IntegrityError):
        with conn.begin_nested():
            conn.execute(
                text(
                    "INSERT INTO cooks (id, owner_id, cut_id, number, method, method_key,"
                    " name_search, method_search, notes_search, cooking_temperature_c,"
                    " cooking_time_min, favorite, position, created_at, updated_at)"
                    " VALUES (:id, :owner, :cut, 2, 'Smoker', 'smoker', '', 'smoker', '', 110,"
                    " 720, false, 2, now(), now())"
                ),
                twin,
            )


def test_downgrade_restores_columns(old_schema):
    conn, config, user = old_schema
    cook_id = add_cook(conn, user, last_cooked=date(2026, 11, 15), weight_kg=5, rating=4)
    upgrade(conn, config)
    conn.execute(
        text(
            "INSERT INTO cooking_sessions (id, cook_id, day, weight_kg, rating, notes_search,"
            " created_at, updated_at) VALUES (gen_random_uuid(), :c, '2026-12-01', 6, 2, '',"
            " now(), now())"
        ),
        {"c": cook_id},
    )
    command.downgrade(config, "-1")
    row = conn.execute(text("SELECT last_cooked, weight_kg, rating FROM cooks")).mappings().one()
    assert row["last_cooked"] == date(2026, 12, 1)
    assert row["weight_kg"] == Decimal("6.000")
    assert row["rating"] == 2
    upgrade(conn, config)
    (cook,) = cooks(conn)
    assert len(sessions(conn, cook["id"])) == 1
