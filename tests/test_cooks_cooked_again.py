from datetime import UTC, date, datetime

from catalog_factory import signed_in
from cooks_factory import make_cook, make_session
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from low_and_slow_be.cooks.models import CookingSession
from low_and_slow_be.core.clock import get_clock


def cooked_again(client: TestClient, cook, **body):
    return client.post(f"/api/cooks/{cook.id}/cooked-again", json=body)


def at(client: TestClient, moment: datetime) -> None:
    client.app.dependency_overrides[get_clock] = lambda: lambda: moment


def test_cooked_again_moves_forward_and_sets_rating(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user, notes="Juicy", sessions=0)
    make_session(db_session, cook, rating=3)
    at(client, datetime(2026, 11, 19, 12, 0, tzinfo=UTC))
    response = cooked_again(client, cook, day="2026-11-18", rating=5)
    assert response.status_code == 200
    body = response.json()
    assert body["last_cooked"] == "2026-11-18"
    assert body["rating"] == 5
    assert body["notes"] == "Juicy"


def test_earlier_day_keeps_last_cooked(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user)
    at(client, datetime(2026, 11, 19, 12, 0, tzinfo=UTC))
    body = cooked_again(client, cook, day="2026-10-01", notes="  Second try  ").json()
    assert body["last_cooked"] == "2026-11-15"
    assert body["notes"] == "Second try"


def test_without_notes_keeps_notes(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user, notes="Juicy", sessions=0)
    make_session(db_session, cook, rating=4)
    at(client, datetime(2026, 11, 19, 12, 0, tzinfo=UTC))
    body = cooked_again(client, cook, day="2026-11-16").json()
    assert body["notes"] == "Juicy"
    assert body["rating"] == 4
    blank = cooked_again(client, cook, day="2026-11-16", notes="  ", rating=None).json()
    assert blank["notes"] is None
    assert blank["rating"] is None


def test_cooked_again_future_day_422(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user)
    at(client, datetime(2026, 11, 19, 23, 30, tzinfo=UTC))
    assert cooked_again(client, cook, day="2026-11-20").status_code == 200
    response = cooked_again(client, cook, day="2026-11-21")
    assert response.status_code == 422
    assert [e["loc"][-1] for e in response.json()["errors"]] == ["day"]


def test_cooked_again_other_user_404(client: TestClient, db_session: DbSession):
    other = signed_in(client, db_session, "b")
    cook = make_cook(db_session, other)
    signed_in(client, db_session, "a")
    assert cooked_again(client, cook, day="2026-11-16").status_code == 404


def test_cooked_again_notes_with_nul_is_422(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user)
    at(client, datetime(2026, 11, 19, 12, 0, tzinfo=UTC))
    response = cooked_again(client, cook, day="2026-11-18", notes="a\u0000b")
    assert response.status_code == 422
    assert [e["loc"][-1] for e in response.json()["errors"]] == ["notes"]


def test_cooked_again_with_null_rating_clears_it(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user, sessions=0)
    make_session(db_session, cook, rating=4)
    at(client, datetime(2026, 11, 19, 12, 0, tzinfo=UTC))
    response = cooked_again(client, cook, day="2026-11-18", rating=None)
    assert response.status_code == 200
    assert response.json()["rating"] is None
    assert client.get(f"/api/cooks/{cook.id}").json()["rating"] is None


def test_cooked_again_without_rating_keeps_it(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user, sessions=0)
    make_session(db_session, cook, rating=4)
    at(client, datetime(2026, 11, 19, 12, 0, tzinfo=UTC))
    response = cooked_again(client, cook, day="2026-11-18")
    assert response.status_code == 200
    assert response.json()["rating"] == 4


def test_unsent_rating_does_not_touch_an_older_session(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user, sessions=0)
    make_session(db_session, cook, day=date(2026, 11, 1), rating=2)
    make_session(db_session, cook, day=date(2026, 11, 15), rating=5)
    at(client, datetime(2026, 11, 19, 12, 0, tzinfo=UTC))
    # On the day of an existing session: its rating stays.
    assert cooked_again(client, cook, day="2026-11-01").status_code == 200
    ratings = db_session.scalars(
        select(CookingSession.rating).where(CookingSession.cook_id == cook.id).order_by("day")
    ).all()
    assert list(ratings) == [2, 5]
    # A new session earlier than the latest does not copy the latest rating.
    assert cooked_again(client, cook, day="2026-10-01").json()["rating"] == 5
    ratings = db_session.scalars(
        select(CookingSession.rating).where(CookingSession.cook_id == cook.id).order_by("day")
    ).all()
    assert list(ratings) == [None, 2, 5]
