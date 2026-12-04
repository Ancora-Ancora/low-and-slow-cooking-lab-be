from datetime import date

import pytest
from catalog_factory import add_custom_animal, add_custom_cut, signed_in
from cooks_factory import BRISKET, make_cook, make_session
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as DbSession


def error_fields(response) -> list[str]:
    return [e["loc"][-1] for e in response.json()["errors"]]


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


def test_patch_changes_cut(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user)
    response = client.patch(f"/api/cooks/{cook.id}", json={"cut_id": BRISKET})
    assert response.status_code == 200
    assert response.json()["cut"]["names"]["en"] == "Brisket"
    assert response.json()["cut"]["chart"]["style"]["id"] == "american"


def test_patch_cut_not_visible_422(client: TestClient, db_session: DbSession):
    other = signed_in(client, db_session, "b")
    cut = add_custom_cut(db_session, other, add_custom_animal(db_session, other, "Yak"), "Yak leg")
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user)
    response = client.patch(f"/api/cooks/{cook.id}", json={"cut_id": cut.id})
    assert response.status_code == 422
    assert error_fields(response) == ["cut_id"]


def test_patch_does_not_move_last_cooked(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user)
    body = client.patch(f"/api/cooks/{cook.id}", json={"notes": "Juicy"}).json()
    assert body["notes"] == "Juicy"
    assert body["last_cooked"] == "2026-11-15"


def test_patch_clears_rating_and_leaves_the_rest(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user, name="Sunday", sessions=0)
    make_session(db_session, cook, rating=4, weight_kg=2.5)
    body = client.patch(f"/api/cooks/{cook.id}", json={"rating": None}).json()
    assert body["rating"] is None
    assert "weight_kg" not in body
    assert body["name"] == "Sunday"


def test_patch_stores_favorite(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user)
    assert client.patch(f"/api/cooks/{cook.id}", json={"favorite": True}).json()["favorite"]


def test_patch_recomputes_search_columns(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user)
    client.patch(
        f"/api/cooks/{cook.id}", json={"name": "Già Pronto", "notes": "Dolce", "method": "Oven"}
    )
    db_session.refresh(cook)
    assert (cook.name_search, cook.notes_search) == ("giapronto", "dolce")
    assert (cook.method_key, cook.method_search) == ("oven", "oven")


@pytest.mark.parametrize("values", [{"cut_id": None}, {"method": None}])
def test_patch_null_cut_or_method_422(client: TestClient, db_session: DbSession, values):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user)
    response = client.patch(f"/api/cooks/{cook.id}", json=values)
    assert response.status_code == 422
    assert error_fields(response) == list(values)


def test_patch_last_cooked_422(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user)
    response = client.patch(f"/api/cooks/{cook.id}", json={"last_cooked": "2026-11-16"})
    assert response.status_code == 422


def test_delete_cook(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user)
    assert client.delete(f"/api/cooks/{cook.id}").status_code == 204
    assert client.get(f"/api/cooks/{cook.id}").status_code == 404


def test_method_spelling_excludes_self(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user, method="Smoker")
    body = client.patch(f"/api/cooks/{cook.id}", json={"method": "smoker"}).json()
    assert body["method"] == "smoker"


def test_patch_answers_what_is_stored(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user)
    patched = client.patch(
        f"/api/cooks/{cook.id}",
        json={"cooking_temperature_c": 107.225},
    ).json()
    read = client.get(f"/api/cooks/{cook.id}").json()
    assert patched["cooking_temperature_c"] == 107.23
    assert patched == {k: v for k, v in read.items() if k != "sessions"}


def test_update_notes_with_nul_is_422(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user)
    response = client.patch(f"/api/cooks/{cook.id}", json={"notes": "a\u0000b"})
    assert response.status_code == 422
    assert error_fields(response) == ["notes"]
