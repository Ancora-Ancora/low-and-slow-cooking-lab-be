from datetime import date

import pytest
from catalog_factory import signed_in
from cooks_factory import make_cook, make_session
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as DbSession


def test_read_cook(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user)
    body = client.get(f"/api/cooks/{cook.id}").json()
    assert body["id"] == str(cook.id)
    assert body["cut"]["names"]["it"] == "Punta di petto"
    assert body["cut"]["chart"]["animal"]["id"] == "beef"
    assert body["cut"]["chart"]["style"]["id"] == "italian"


def test_read_a_cook_with_its_sessions_latest_first(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user, sessions=0)
    old = make_session(db_session, cook, day=date(2026, 1, 1), rating=3)
    first = make_session(db_session, cook, day=date(2026, 5, 1))
    second = make_session(db_session, cook, day=date(2026, 5, 1))
    new = make_session(db_session, cook, day=date(2026, 9, 1), weight_kg=2.5, notes="n")
    body = client.get(f"/api/cooks/{cook.id}").json()
    assert [s["id"] for s in body["sessions"]] == [str(x.id) for x in (new, second, first, old)]
    assert body["sessions"][0]["weight_kg"] == 2.5
    assert body["session_count"] == 4
    assert body["last_cooked"] == "2026-09-01"


def test_average_of_rated_sessions(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user, sessions=0)
    for day, rating in ((1, 5), (2, 4), (3, None)):
        make_session(db_session, cook, day=date(2026, 1, day), rating=rating)
    body = client.get(f"/api/cooks/{cook.id}").json()
    assert body["rating"] == 4.5
    assert client.get("/api/cooks").json()[0]["rating"] == 4.5


def test_no_rated_session(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user)
    assert client.get(f"/api/cooks/{cook.id}").json()["rating"] is None
    assert client.get("/api/cooks").json()[0]["rating"] is None


def test_other_users_cook_404(client: TestClient, db_session: DbSession):
    owner = signed_in(client, db_session, "owner")
    cook = make_cook(db_session, owner)
    owner_cookie = client.headers["Cookie"]
    signed_in(client, db_session, "other")
    url = f"/api/cooks/{cook.id}"
    for response in (
        client.get(url),
        client.patch(url, json={"notes": "x"}),
        client.delete(url),
    ):
        assert response.status_code == 404
        assert response.headers["content-type"].startswith("application/problem+json")
    client.headers["Cookie"] = owner_cookie
    assert client.get(url).status_code == 200


@pytest.mark.parametrize("cook_id", ["nope", "00000000-0000-0000-0000-000000000000", "a%00b"])
def test_unknown_or_malformed_id_404(client: TestClient, db_session: DbSession, cook_id):
    signed_in(client, db_session, "a")
    assert client.get(f"/api/cooks/{cook_id}").status_code == 404


def test_delete_cook(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user)
    assert client.delete(f"/api/cooks/{cook.id}").status_code == 204
    assert client.get(f"/api/cooks/{cook.id}").status_code == 404
