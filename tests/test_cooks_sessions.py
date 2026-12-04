from datetime import UTC, datetime

from catalog_factory import signed_in
from cooks_factory import PUNTA_DI_PETTO, make_cook, make_session
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from low_and_slow_be.cooks.models import CookingSession
from low_and_slow_be.core.clock import get_clock

BODY = {
    "cut_id": PUNTA_DI_PETTO,
    "method": "Smoker",
    "cooking_temperature_c": 110,
    "core_temperature_c": 93,
    "cooking_time_min": 600,
    "day": "2026-11-15",
}


def url(cook, session) -> str:
    return f"/api/cooks/{cook.id}/sessions/{session.id}"


def count_sessions(db: DbSession) -> int:
    return db.scalar(select(func.count()).select_from(CookingSession)) or 0


def test_correct_the_weight(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user, sessions=0)
    session = make_session(db_session, cook, weight_kg=2.5, rating=4, notes="n")
    response = client.patch(url(cook, session), json={"weight_kg": 3.1234})
    assert response.status_code == 200
    body = response.json()
    assert body["id"] == str(session.id)
    assert body["weight_kg"] == 3.123
    assert (body["rating"], body["notes"], body["day"]) == (4, "n", "2026-11-15")
    assert client.get(f"/api/cooks/{cook.id}").json()["sessions"][0]["weight_kg"] == 3.123


def test_null_clears_weight_rating_and_notes(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user, sessions=0)
    session = make_session(db_session, cook, weight_kg=2.5, rating=4, notes="n")
    response = client.patch(
        url(cook, session), json={"weight_kg": None, "rating": None, "notes": None}
    )
    assert response.status_code == 200
    body = response.json()
    assert (body["weight_kg"], body["rating"], body["notes"]) == (None, None, None)
    assert client.get(f"/api/cooks/{cook.id}").json()["rating"] is None


def test_blank_notes_become_none_and_day_changes(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user, sessions=0)
    session = make_session(db_session, cook, notes="n")
    body = client.patch(url(cook, session), json={"notes": "   ", "day": "2026-10-01"}).json()
    assert (body["notes"], body["day"]) == (None, "2026-10-01")


def test_invalid_values_are_refused(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user, sessions=0)
    session = make_session(db_session, cook)
    for bad in (
        {"day": None},
        {"weight_kg": 0},
        {"weight_kg": 200.5},
        {"rating": 0},
        {"rating": 6},
        {"rating": 2.5},
        {"notes": "x" * 10001},
        {"extra": 1},
    ):
        assert client.patch(url(cook, session), json=bad).status_code == 422, bad


def test_day_in_the_future_is_refused(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user, sessions=0)
    session = make_session(db_session, cook)
    client.app.dependency_overrides[get_clock] = lambda: (
        lambda: datetime(2026, 11, 20, 12, tzinfo=UTC)
    )
    assert client.patch(url(cook, session), json={"day": "2026-11-21"}).status_code == 200
    response = client.patch(url(cook, session), json={"day": "2026-11-22"})
    assert response.status_code == 422
    assert [e["loc"][-1] for e in response.json()["errors"]] == ["day"]


def test_editing_the_notes_updates_the_search(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user, sessions=0)
    session = make_session(db_session, cook, notes="smoky bark")

    def found(q: str) -> list[str]:
        return [c["id"] for c in client.get("/api/cooks", params={"q": q}).json()]

    assert found("smoky") == [str(cook.id)]
    client.patch(url(cook, session), json={"notes": "Tender Crust"})
    assert found("crust") == [str(cook.id)]
    assert found("smoky") == []
    client.patch(url(cook, session), json={"notes": None})
    assert found("crust") == []


def test_session_of_another_user(client: TestClient, db_session: DbSession):
    other = signed_in(client, db_session, "b")
    cook = make_cook(db_session, other, sessions=0)
    session = make_session(db_session, cook, rating=2)
    signed_in(client, db_session, "a")
    assert client.patch(url(cook, session), json={"rating": 5}).status_code == 404
    assert client.delete(url(cook, session)).status_code == 404
    db_session.expire_all()
    assert session.rating == 2
    assert count_sessions(db_session) == 1


def test_session_under_another_cook_is_404(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    one = make_cook(db_session, user, sessions=0)
    two = make_cook(db_session, user, sessions=0)
    session = make_session(db_session, two, rating=2)
    make_session(db_session, one)
    assert client.patch(url(one, session), json={"rating": 5}).status_code == 404
    assert client.delete(url(one, session)).status_code == 404
    assert client.delete(f"/api/cooks/{one.id}/sessions/not-a-uuid").status_code == 404
    assert client.patch(f"/api/cooks/bad/sessions/{session.id}", json={}).status_code == 404
    assert count_sessions(db_session) == 2


def test_delete_one_of_several_sessions(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user, sessions=0)
    keep = make_session(db_session, cook, rating=4)
    drop = make_session(db_session, cook, rating=2)
    response = client.delete(url(cook, drop))
    assert response.status_code == 200
    assert response.json() == {"cook_deleted": False}
    body = client.get(f"/api/cooks/{cook.id}").json()
    assert [s["id"] for s in body["sessions"]] == [str(keep.id)]
    assert (body["session_count"], body["rating"]) == (1, 4)


def test_delete_the_only_session(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user, sessions=0)
    session = make_session(db_session, cook)
    response = client.delete(url(cook, session))
    assert response.status_code == 200
    assert response.json() == {"cook_deleted": True}
    assert client.get(f"/api/cooks/{cook.id}").status_code == 404
    assert count_sessions(db_session) == 0


def test_delete_a_cook(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user, sessions=0)
    make_session(db_session, cook)
    make_session(db_session, cook)
    other = make_cook(db_session, user)
    assert client.delete(f"/api/cooks/{cook.id}").status_code == 204
    assert client.get(f"/api/cooks/{cook.id}").status_code == 404
    assert count_sessions(db_session) == 1
    assert client.get(f"/api/cooks/{other.id}").status_code == 200


def test_number_not_reused_after_a_delete(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    first = client.post("/api/cooks/cookings", json=BODY).json()["cook"]
    second = client.post("/api/cooks/cookings", json={**BODY, "method": "Oven"}).json()["cook"]
    assert (first["number"], second["number"]) == (1, 2)
    assert client.delete(f"/api/cooks/{second['id']}").status_code == 204
    third = client.post("/api/cooks/cookings", json={**BODY, "method": "Grill"}).json()["cook"]
    assert third["number"] == 3
