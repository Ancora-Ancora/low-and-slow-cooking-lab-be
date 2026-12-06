from datetime import UTC, datetime

import pytest
from accounts_factory import make_user
from catalog_factory import add_custom_animal, add_custom_cut
from cooks_factory import make_cook, make_session
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DbSession

from low_and_slow_be.catalog.models import Cut
from low_and_slow_be.cooks.models import Cook

NOW = datetime(2026, 11, 19, tzinfo=UTC)


def _cook(user, cut) -> Cook:
    return Cook(
        owner_id=user.id,
        cut_id=cut.id,
        method="Smoking",
        method_key="smoking",
        name_search="",
        method_search="smoking",
        notes_search="",
        favorite=False,
        position=1,
        number=1,
        created_at=NOW,
        updated_at=NOW,
    )


def _user_and_cut(db: DbSession):
    user = make_user(db, now=NOW)
    animal = add_custom_animal(db, user, "Yak")
    cut = add_custom_cut(db, user, animal, "Yak shoulder")
    return user, cut


def test_rating_check_refuses_six(db_session: DbSession):
    user, cut = _user_and_cut(db_session)
    cook = make_cook(db_session, user, cut.id)
    with pytest.raises(IntegrityError):
        make_session(db_session, cook, rating=6)


def test_user_units_default_metric(db_session: DbSession):
    user = make_user(db_session, now=NOW)
    db_session.refresh(user)
    assert user.units == "metric"


def test_deleting_user_with_cook_of_custom_cut(db_session: DbSession):
    user, cut = _user_and_cut(db_session)
    cook = _cook(user, cut)
    db_session.add(cook)
    db_session.flush()
    cut_id, cook_id = cut.id, cook.id
    db_session.expire_all()

    db_session.delete(user)
    db_session.flush()
    db_session.expire_all()

    assert db_session.get(Cook, cook_id) is None
    assert db_session.scalar(select(Cut).where(Cut.id == cut_id)) is None


def test_cut_in_use_cannot_be_deleted_directly(db_session: DbSession):
    user, cut = _user_and_cut(db_session)
    db_session.add(_cook(user, cut))
    db_session.flush()
    db_session.delete(cut)
    with pytest.raises(IntegrityError):
        db_session.flush()
