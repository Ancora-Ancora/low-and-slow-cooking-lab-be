from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from accounts_factory import make_user
from cooks_factory import BRISKET, PUNTA_DI_PETTO, make_cook, make_session
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session as DbSession

from low_and_slow_be.catalog.keys import search_key
from low_and_slow_be.cooks import identity as ident
from low_and_slow_be.cooks import models as m
from low_and_slow_be.cooks.identity import (
    Identity,
    SameIdentity,
    SessionValues,
    consolidate,
    record_cooking,
    reidentify,
)

NOW = datetime(2026, 11, 20, 12, 0, tzinfo=UTC)
IDENTITY = Identity(PUNTA_DI_PETTO, "Sous vide", Decimal("68"), Decimal("60"), 1440)
SESSION = SessionValues(day=date(2026, 11, 15), weight_kg=None, rating=None, notes=None)


def cooks_of(db: DbSession, user) -> list[m.Cook]:
    return list(db.scalars(select(m.Cook).where(m.Cook.owner_id == user.id)))


def sessions_of(db: DbSession, cook: m.Cook) -> int:
    return db.scalar(select(func.count()).where(m.CookingSession.cook_id == cook.id))


def make_with(db: DbSession, user, identity: Identity, **values) -> m.Cook:
    """A cook with this identity and no session, to make merge scenarios from."""
    return make_cook(
        db,
        user,
        identity.cut_id,
        method=identity.method,
        cooking_temperature_c=identity.cooking_temperature_c,
        core_temperature_c=identity.core_temperature_c,
        cooking_time_min=identity.cooking_time_min,
        sessions=0,
        **values,
    )


def test_same_parameters_make_the_same_cook(db_session: DbSession):
    user = make_user(db_session, now=NOW)
    first = record_cooking(db_session, user, IDENTITY, SESSION, NOW)
    again = record_cooking(db_session, user, replace(IDENTITY, method="sous vide"), SESSION, NOW)
    assert first.new_cook is True
    assert again.new_cook is False
    assert again.cook.id == first.cook.id
    assert first.cook.method == "Sous vide"  # the first spelling stays
    assert len(cooks_of(db_session, user)) == 1
    assert sessions_of(db_session, first.cook) == 2


def test_one_degree_makes_another_cook(db_session: DbSession):
    user = make_user(db_session, now=NOW)
    first = record_cooking(db_session, user, IDENTITY, SESSION, NOW)
    other = record_cooking(
        db_session, user, replace(IDENTITY, core_temperature_c=Decimal("61")), SESSION, NOW
    )
    assert other.new_cook is True
    assert other.cook.id != first.cook.id
    assert (first.cook.number, other.cook.number) == (1, 2)


def test_another_users_cook_does_not_count(db_session: DbSession):
    one = make_user(db_session, now=NOW)
    two = make_user(db_session, now=NOW, subject="other")
    record_cooking(db_session, one, IDENTITY, SESSION, NOW)
    other = record_cooking(db_session, two, IDENTITY, SESSION, NOW)
    assert other.new_cook is True
    assert other.cook.number == 1


def test_second_cook_of_a_cut_is_numbered_2(db_session: DbSession):
    user = make_user(db_session, now=NOW)
    record_cooking(db_session, user, IDENTITY, SESSION, NOW)
    second = record_cooking(db_session, user, replace(IDENTITY, cooking_time_min=60), SESSION, NOW)
    other_cut = record_cooking(db_session, user, replace(IDENTITY, cut_id=BRISKET), SESSION, NOW)
    assert second.cook.number == 2
    assert other_cut.cook.number == 1


def test_a_new_cook_goes_last_in_the_list(db_session: DbSession):
    user = make_user(db_session, now=NOW)
    first = record_cooking(db_session, user, IDENTITY, SESSION, NOW)
    second = record_cooking(db_session, user, replace(IDENTITY, cooking_time_min=60), SESSION, NOW)
    assert (first.cook.position, second.cook.position) == (1, 2)


def test_missing_value_counts_as_a_value(db_session: DbSession):
    user = make_user(db_session, now=NOW)
    bare = replace(IDENTITY, core_temperature_c=None)
    first = record_cooking(db_session, user, bare, SESSION, NOW)
    assert record_cooking(db_session, user, bare, SESSION, NOW).cook.id == first.cook.id
    assert record_cooking(db_session, user, IDENTITY, SESSION, NOW).new_cook is True
    # Two such cooks can only exist from before the constraint: consolidate merges them.
    db_session.execute(text("ALTER TABLE cooks DROP CONSTRAINT uq_cooks_identity"))
    twin = make_with(db_session, user, bare, number=9)
    make_session(db_session, twin)
    assert len(cooks_of(db_session, user)) == 3
    assert consolidate(db_session, user.id) == 1
    assert len(cooks_of(db_session, user)) == 2


def test_concurrent_record_ends_in_one_cook(db_session: DbSession, monkeypatch):
    user = make_user(db_session, now=NOW)
    real_find = ident._find_cook
    misses = []

    def miss_once(db, owner_id, identity, exclude_id=None):
        if not misses:
            misses.append(True)
            make_with(db, user, identity)  # the twin another transaction has just inserted
            make_session(db, db.scalars(select(m.Cook)).one())
            return None
        return real_find(db, owner_id, identity, exclude_id)

    monkeypatch.setattr(ident, "_find_cook", miss_once)
    recorded = record_cooking(db_session, user, IDENTITY, SESSION, NOW)
    assert misses
    assert recorded.new_cook is False
    (cook,) = cooks_of(db_session, user)
    assert recorded.cook.id == cook.id
    assert sessions_of(db_session, cook) == 2


def test_reidentify_edits_the_identity(db_session: DbSession):
    user = make_user(db_session, now=NOW)
    cook = record_cooking(db_session, user, IDENTITY, SESSION, NOW).cook
    edited = replace(IDENTITY, method="Oven", cooking_time_min=90)
    result = reidentify(db_session, user, cook, edited, merge=False, now=NOW)
    assert result is cook
    assert (cook.method, cook.method_key, cook.method_search) == ("Oven", "oven", "oven")
    assert cook.cooking_time_min == 90
    assert cook.number == 1


def test_reidentify_clash_raises_same_identity(db_session: DbSession):
    user = make_user(db_session, now=NOW)
    record_cooking(db_session, user, replace(IDENTITY, cooking_time_min=30), SESSION, NOW)
    twin = record_cooking(db_session, user, IDENTITY, SESSION, NOW).cook
    other = record_cooking(db_session, user, replace(IDENTITY, cooking_time_min=60), SESSION, NOW)
    with pytest.raises(SameIdentity) as raised:
        reidentify(db_session, user, other.cook, IDENTITY, merge=False, now=NOW)
    assert raised.value.status_code == 409
    assert raised.value.same_cook_id == str(twin.id)
    assert raised.value.same_cook_number == 2
    assert other.cook.cooking_time_min == 60


def test_reidentify_merge_returns_other_cook(db_session: DbSession):
    user = make_user(db_session, now=NOW)
    target = record_cooking(db_session, user, IDENTITY, SESSION, NOW).cook
    source = record_cooking(
        db_session, user, replace(IDENTITY, cooking_time_min=60), SESSION, NOW
    ).cook
    source_id = source.id
    result = reidentify(db_session, user, source, IDENTITY, merge=True, now=NOW)
    assert result.id == target.id
    assert db_session.get(m.Cook, source_id) is None
    assert sessions_of(db_session, result) == 2


def test_reidentify_new_cut_takes_next_number(db_session: DbSession):
    user = make_user(db_session, now=NOW)
    brisket = replace(IDENTITY, cut_id=BRISKET, cooking_time_min=30)
    record_cooking(db_session, user, brisket, SESSION, NOW)
    cook = record_cooking(db_session, user, IDENTITY, SESSION, NOW).cook
    other = record_cooking(db_session, user, replace(IDENTITY, cooking_time_min=60), SESSION, NOW)
    assert (cook.number, other.cook.number) == (1, 2)
    moved = replace(IDENTITY, cut_id=BRISKET, cooking_time_min=60)
    reidentify(db_session, user, other.cook, moved, merge=False, now=NOW)
    assert (other.cook.cut_id, other.cook.number) == (BRISKET, 2)
    reidentify(db_session, user, cook, replace(IDENTITY, cut_id=BRISKET), merge=False, now=NOW)
    assert cook.number == 3


# merge_cooks, through reidentify(merge=True): the cook that was cooked most recently gives the
# name and the position, notes are joined, a favorite stays one.


def merge_pair(db, user, *, target_day, source_day, target=None, source=None):
    """A target and a source cook (edit the source to the target's identity) and the merge."""
    t = make_with(db, user, IDENTITY, **(target or {}))
    make_session(db, t, day=target_day)
    s = make_with(db, user, replace(IDENTITY, cooking_time_min=60), **(source or {}))
    make_session(db, s, day=source_day)
    return reidentify(db, user, s, IDENTITY, merge=True, now=NOW)


def test_merge_recent_non_favorite_with_favorite_is_last_favorite(db_session: DbSession):
    user = make_user(db_session, now=NOW)
    make_cook(db_session, user, favorite=True, position=1, cooking_time_min=1)
    last_favorite = make_cook(db_session, user, favorite=True, position=2, cooking_time_min=2)
    merged = merge_pair(
        db_session,
        user,
        target_day=date(2026, 11, 1),
        source_day=date(2026, 11, 10),
        target={"favorite": True, "position": 3, "name": "Old"},
        source={"favorite": False, "position": 9, "name": "New"},
    )
    assert merged.favorite is True
    assert merged.name == "New"
    assert merged.position > last_favorite.position
    assert merged.position == 4


def test_merge_recent_without_name_takes_the_other_name(db_session: DbSession):
    user = make_user(db_session, now=NOW)
    merged = merge_pair(
        db_session,
        user,
        target_day=date(2026, 11, 1),
        source_day=date(2026, 11, 10),
        target={"name": "Old name"},
        source={"name": None},
    )
    assert merged.name == "Old name"
    assert merged.name_search == search_key("Old name")


def test_merge_equal_days_keeps_target_name_and_position(db_session: DbSession):
    user = make_user(db_session, now=NOW)
    day = date(2026, 11, 5)
    merged = merge_pair(
        db_session,
        user,
        target_day=day,
        source_day=day,
        target={"name": "Target", "position": 5},
        source={"name": "Source", "position": 1},
    )
    assert (merged.name, merged.position) == ("Target", 5)


@pytest.mark.parametrize("recent", ["target", "source"])
def test_merge_source_without_notes_keeps_notes_unchanged(db_session: DbSession, recent):
    user = make_user(db_session, now=NOW)
    old, new = date(2026, 11, 1), date(2026, 11, 10)
    merged = merge_pair(
        db_session,
        user,
        target_day=new if recent == "target" else old,
        source_day=new if recent == "source" else old,
        target={"notes": "Keep me"},
        source={"notes": None},
    )
    assert merged.notes == "Keep me"
    assert merged.notes_search == search_key("Keep me")


def test_merge_joins_both_notes(db_session: DbSession):
    user = make_user(db_session, now=NOW)
    merged = merge_pair(
        db_session,
        user,
        target_day=date(2026, 11, 10),
        source_day=date(2026, 11, 1),
        target={"notes": "First"},
        source={"notes": "Second"},
    )
    assert merged.notes == "First\n\nSecond"


def test_factory_number_raises_the_counter(db_session: DbSession):
    user = make_user(db_session, now=NOW)
    make_cook(db_session, user)  # the counter exists, at 1
    make_cook(db_session, user, number=9)
    assert ident.next_number(db_session, user.id, PUNTA_DI_PETTO) == 10
