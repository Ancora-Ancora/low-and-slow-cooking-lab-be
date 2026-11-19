from datetime import UTC, datetime

import pytest
from accounts_factory import make_user
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DbSession

from low_and_slow_be.accounts.models import User
from low_and_slow_be.catalog.models import (
    Animal,
    ButcherChart,
    CustomCutCounter,
    Cut,
    NameKey,
)

NOW = datetime(2026, 11, 17, tzinfo=UTC)


def _chart(db: DbSession) -> ButcherChart:
    db.add(Animal(id="test-animal", name_it="Manzo", name_en="Beef", position=1, created_at=NOW))
    db.flush()
    chart = ButcherChart(id="test-chart", animal_id="test-animal")
    db.add(chart)
    db.flush()
    return chart


def _cut(chart_id: str, id: str, number: int, owner_id=None) -> Cut:
    return Cut(
        id=id,
        chart_id=chart_id,
        owner_id=owner_id,
        number=number,
        name_it="Taglio",
        name_en="Cut",
        has_area=True,
        created_at=NOW,
    )


def test_two_catalog_cuts_cannot_share_a_number(db_session: DbSession):
    chart = _chart(db_session)
    db_session.add(_cut(chart.id, "test-chart-1", 1))
    db_session.flush()
    db_session.add(_cut(chart.id, "test-chart-1b", 1))
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_cut_number_must_be_positive(db_session: DbSession):
    chart = _chart(db_session)
    db_session.add(_cut(chart.id, "test-chart-0", 0))
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_name_key_needs_exactly_one_target(db_session: DbSession):
    _chart(db_session)
    db_session.add(NameKey(name_key="x", search_key="x"))
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_deleting_a_user_deletes_owned_rows(db_session: DbSession):
    user = make_user(db_session, now=NOW)
    chart = _chart(db_session)
    db_session.add_all(
        [
            Animal(id="u-animal", owner_id=user.id, name_it="A", name_en="A", created_at=NOW),
            _cut(chart.id, "u-cut", 100, owner_id=user.id),
            CustomCutCounter(chart_id=chart.id, owner_id=user.id, last_number=100),
        ]
    )
    db_session.flush()
    db_session.execute(User.__table__.delete().where(User.id == user.id))
    db_session.expire_all()
    assert db_session.scalars(select(Animal).where(Animal.id == "u-animal")).all() == []
    assert db_session.scalars(select(Cut).where(Cut.id == "u-cut")).all() == []
    assert db_session.scalars(select(CustomCutCounter)).all() == []
    assert db_session.get(Animal, "test-animal") is not None
