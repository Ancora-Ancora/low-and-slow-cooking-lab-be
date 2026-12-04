from datetime import UTC, datetime

import pytest
from catalog_factory import add_custom_animal, add_custom_cut, signed_in
from cooks_factory import BRISKET, PUNTA_DI_PETTO, make_cook, make_session
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as DbSession

from low_and_slow_be.cooks.repository import visible_cook
from low_and_slow_be.core.clock import get_clock

BODY = {"cut_id": PUNTA_DI_PETTO, "method": "Smoker", "last_cooked": "2026-11-15"}


def create(client: TestClient, **values):
    return client.post("/api/cooks", json={**BODY, **values})


def error_fields(response) -> list[str]:
    return [e["loc"][-1] for e in response.json()["errors"]]


def at(client: TestClient, moment: datetime) -> None:
    client.app.dependency_overrides[get_clock] = lambda: lambda: moment


def test_create_cook(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    response = create(client, cooking_temperature_c=110)
    assert response.status_code == 201
    body = response.json()
    assert body["cooking_temperature_c"] == 110
    assert body["method"] == "Smoker"
    assert body["last_cooked"] == "2026-11-15"
    assert body["favorite"] is False
    assert body["rating"] is None
    assert body["name"] is None
    assert body["cut"]["id"] == PUNTA_DI_PETTO
    assert body["cut"]["names"]["it"] == "Punta di petto"
    assert body["cut"]["chart"]["animal"]["id"] == "beef"
    assert body["cut"]["chart"]["style"]["id"] == "italian"


def test_create_cook_of_another_users_cut_422(client: TestClient, db_session: DbSession):
    other = signed_in(client, db_session, "b")
    cut = add_custom_cut(db_session, other, add_custom_animal(db_session, other, "Yak"), "Yak leg")
    signed_in(client, db_session, "a")
    response = create(client, cut_id=cut.id)
    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/problem+json")
    assert error_fields(response) == ["cut_id"]


def test_create_cook_with_unknown_cut_422(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    assert error_fields(create(client, cut_id="nope")) == ["cut_id"]


def test_create_cook_without_method_422(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    response = create(client, method="  ")
    assert response.status_code == 422
    assert error_fields(response) == ["method"]


def test_blank_name_and_notes_stored_as_null(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    body = create(client, name="   ", notes=" \n ").json()
    assert body["name"] is None
    assert body["notes"] is None


def test_text_is_trimmed(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    body = create(client, name="  Sunday ", method=" Smoker ", notes=" ok ").json()
    assert (body["name"], body["method"], body["notes"]) == ("Sunday", "Smoker", "ok")


@pytest.mark.parametrize(
    ("values", "field"),
    [
        ({"method": "x" * 41}, "method"),
        ({"name": "x" * 61}, "name"),
        ({"notes": "x" * 10001}, "notes"),
        ({"name": "a\x00b"}, "name"),
        ({"method": "a\tb"}, "method"),
        ({"cooking_temperature_c": 500.1}, "cooking_temperature_c"),
        ({"cooking_temperature_c": -1}, "cooking_temperature_c"),
        ({"core_temperature_c": 150.1}, "core_temperature_c"),
        ({"cooking_time_min": 0}, "cooking_time_min"),
        ({"cooking_time_min": 20161}, "cooking_time_min"),
        ({"weight_kg": 0.009}, "weight_kg"),
        ({"weight_kg": 200.5}, "weight_kg"),
        ({"rating": 6}, "rating"),
        ({"rating": 0}, "rating"),
        ({"rating": 2.5}, "rating"),
        ({"last_cooked": "2999-01-01"}, "last_cooked"),
    ],
)
def test_invalid_values_422(client: TestClient, db_session: DbSession, values, field):
    signed_in(client, db_session, "a")
    response = create(client, **values)
    assert response.status_code == 422
    assert error_fields(response) == [field]


def test_valid_limits_accepted(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    response = create(
        client,
        name="x" * 60,
        method="m" * 40,
        notes="n" * 10000,
        cooking_temperature_c=500,
        core_temperature_c=0,
        cooking_time_min=20160,
        weight_kg=0.01,
        rating=5,
    )
    assert response.status_code == 201


def test_decimals_are_json_numbers(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    body = create(client, cooking_temperature_c=107.22, weight_kg=1.234).json()
    assert body["cooking_temperature_c"] == 107.22
    assert body["weight_kg"] == 1.234


def test_last_cooked_tomorrow_utc_accepted(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    at(client, datetime(2026, 11, 19, 23, 30, tzinfo=UTC))
    assert create(client, last_cooked="2026-11-20").status_code == 201


def test_last_cooked_two_days_ahead_refused(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    at(client, datetime(2026, 11, 19, 23, 30, tzinfo=UTC))
    response = create(client, last_cooked="2026-11-21")
    assert response.status_code == 422
    assert error_fields(response) == ["last_cooked"]


def test_read_cook(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user)
    body = client.get(f"/api/cooks/{cook.id}").json()
    assert body["id"] == str(cook.id)
    assert body["cut"]["names"]["it"] == "Punta di petto"
    assert body["cut"]["chart"]["animal"]["id"] == "beef"
    assert body["cut"]["chart"]["style"]["id"] == "italian"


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
    assert body["weight_kg"] == 2.5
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


def test_method_takes_existing_spelling(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    make_cook(db_session, user, method="Slow cooker")
    assert create(client, method="slowcooker").json()["method"] == "Slow cooker"


def test_hyphen_makes_another_method(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    make_cook(db_session, user, method="sous-vide")
    assert create(client, method="sous vide").json()["method"] == "sous vide"


def test_method_spelling_is_per_user(client: TestClient, db_session: DbSession):
    other = signed_in(client, db_session, "b")
    make_cook(db_session, other, method="Slow cooker")
    signed_in(client, db_session, "a")
    assert create(client, method="slowcooker").json()["method"] == "slowcooker"


def test_method_spelling_excludes_self(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user, method="Smoker")
    body = client.patch(f"/api/cooks/{cook.id}", json={"method": "smoker"}).json()
    assert body["method"] == "smoker"


def test_new_cooks_take_the_next_position(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    first = create(client).json()["id"]
    second = create(client, cooking_time_min=60).json()["id"]
    assert [visible_cook(db_session, user.id, i).position for i in (first, second)] == [1, 2]


def test_create_answers_what_is_stored(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    created = create(
        client, cooking_temperature_c=107.225, core_temperature_c=55.555, weight_kg=1.2345
    ).json()
    read = client.get(f"/api/cooks/{created['id']}").json()
    assert read["cooking_temperature_c"] == 107.23
    assert read["core_temperature_c"] == 55.56
    assert read["weight_kg"] == 1.235
    assert created == read


def test_patch_answers_what_is_stored(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user)
    patched = client.patch(
        f"/api/cooks/{cook.id}",
        json={"cooking_temperature_c": 107.225, "weight_kg": 1.2345},
    ).json()
    read = client.get(f"/api/cooks/{cook.id}").json()
    assert (patched["cooking_temperature_c"], patched["weight_kg"]) == (107.23, 1.235)
    assert patched == read


def test_notes_with_nul_is_422_naming_notes(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    response = create(client, notes="a\u0000b")
    assert response.status_code == 422
    assert error_fields(response) == ["notes"]


def test_notes_keep_newlines_and_tabs(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    response = create(client, notes="line one\n\tline two")
    assert response.status_code == 201
    assert response.json()["notes"] == "line one\n\tline two"


def test_update_notes_with_nul_is_422(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user)
    response = client.patch(f"/api/cooks/{cook.id}", json={"notes": "a\u0000b"})
    assert response.status_code == 422
    assert error_fields(response) == ["notes"]
