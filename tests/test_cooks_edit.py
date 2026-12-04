from datetime import date

import pytest
from catalog_factory import add_custom_animal, add_custom_cut, signed_in
from cooks_factory import BRISKET, make_cook, make_session
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as DbSession


def error_fields(response) -> list[str]:
    return [e["loc"][-1] for e in response.json()["errors"]]


def full_cook(db: DbSession, user, **values):
    """A cook with all three parameters set (make_cook leaves them out, like a migrated cook)."""
    values.setdefault("cooking_temperature_c", 110)
    values.setdefault("core_temperature_c", 92)
    values.setdefault("cooking_time_min", 2160)
    return make_cook(db, user, **values)


def test_change_the_cut(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    full_cook(db_session, user, cut_id=BRISKET, cooking_time_min=100)
    cook = full_cook(db_session, user)
    response = client.patch(f"/api/cooks/{cook.id}", json={"cut_id": BRISKET})
    assert response.status_code == 200
    body = response.json()
    assert body["cut"]["names"]["en"] == "Brisket"
    assert body["cut"]["chart"]["style"]["id"] == "american"
    assert body["number"] == 2


def test_cut_not_visible_422(client: TestClient, db_session: DbSession):
    other = signed_in(client, db_session, "b")
    cut = add_custom_cut(db_session, other, add_custom_animal(db_session, other, "Yak"), "Yak leg")
    user = signed_in(client, db_session, "a")
    cook = full_cook(db_session, user)
    response = client.patch(f"/api/cooks/{cook.id}", json={"cut_id": cut.id})
    assert response.status_code == 422
    assert error_fields(response) == ["cut_id"]


def test_editing_does_not_move_last_cooked(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user)
    body = client.patch(f"/api/cooks/{cook.id}", json={"notes": "Juicy"}).json()
    assert body["notes"] == "Juicy"
    assert body["last_cooked"] == "2026-11-15"


def test_clear_the_notes(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user, notes="Juicy", name="Sunday")
    body = client.patch(f"/api/cooks/{cook.id}", json={"notes": None}).json()
    assert body["notes"] is None
    assert body["name"] == "Sunday"


def test_blank_name(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user, name="Sunday")
    body = client.patch(f"/api/cooks/{cook.id}", json={"name": "   "}).json()
    assert body["name"] is None


@pytest.mark.parametrize(
    "field", ["cut_id", "method", "cooking_temperature_c", "core_temperature_c", "cooking_time_min"]
)
def test_parameter_cannot_be_cleared(client: TestClient, db_session: DbSession, field):
    user = signed_in(client, db_session, "a")
    cook = full_cook(db_session, user)
    response = client.patch(f"/api/cooks/{cook.id}", json={field: None})
    assert response.status_code == 422
    assert error_fields(response) == [field]


def test_identity_edit_of_a_migrated_cook_needs_every_parameter(
    client: TestClient, db_session: DbSession
):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user, cooking_temperature_c=110, cooking_time_min=2160)
    response = client.patch(f"/api/cooks/{cook.id}", json={"method": "Oven"})
    assert response.status_code == 422
    assert error_fields(response) == ["core_temperature_c"]
    db_session.refresh(cook)
    assert cook.method == "Smoker"


def test_every_missing_parameter_is_named(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user, cooking_time_min=None)
    response = client.patch(f"/api/cooks/{cook.id}", json={"method": "Oven"})
    assert response.status_code == 422
    assert error_fields(response) == [
        "cooking_temperature_c",
        "core_temperature_c",
        "cooking_time_min",
    ]


def test_identity_edit_may_fill_the_missing_parameters(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user, cooking_time_min=None)
    response = client.patch(
        f"/api/cooks/{cook.id}",
        json={"cooking_temperature_c": 100, "core_temperature_c": 90, "cooking_time_min": 60},
    )
    assert response.status_code == 200
    assert response.json()["cooking_time_min"] == 60


def test_name_only_edit_of_migrated_cook_is_allowed(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user, cooking_time_min=None)
    response = client.patch(f"/api/cooks/{cook.id}", json={"name": "Sunday", "favorite": True})
    assert response.status_code == 200
    assert response.json()["name"] == "Sunday"
    assert response.json()["cooking_time_min"] is None


def test_edit_refused_because_another_cook_matches(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    full_cook(db_session, user, cooking_time_min=100)
    two = full_cook(db_session, user, cooking_time_min=1440)
    three = full_cook(db_session, user, cooking_time_min=2160)
    response = client.patch(f"/api/cooks/{three.id}", json={"cooking_time_min": 1440})
    assert response.status_code == 409
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    assert body["same_cook_id"] == str(two.id)
    assert body["same_cook_number"] == 2
    assert client.get(f"/api/cooks/{three.id}").json()["cooking_time_min"] == 2160


def test_a_refused_edit_changes_nothing(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    two = full_cook(db_session, user, cooking_time_min=1440)
    three = full_cook(db_session, user, cooking_time_min=2160)
    two_id, three_id = two.id, three.id
    response = client.patch(
        f"/api/cooks/{three_id}", json={"cooking_time_min": 1440, "name": "Hi", "favorite": True}
    )
    assert response.status_code == 409
    after = client.get(f"/api/cooks/{three_id}").json()
    assert (after["name"], after["favorite"]) == (None, False)
    assert client.get(f"/api/cooks/{two_id}").json()["session_count"] == 1


def test_merge_on_request(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    full_cook(db_session, user, cooking_time_min=100)
    two = full_cook(db_session, user, cooking_time_min=1440)
    three = full_cook(db_session, user, cooking_time_min=2160)
    two_id, three_id = two.id, three.id
    response = client.patch(
        f"/api/cooks/{three_id}", json={"cooking_time_min": 1440, "merge": True}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["id"] == str(two_id)
    assert body["number"] == 2
    assert body["session_count"] == 2
    detail = client.get(f"/api/cooks/{two_id}").json()
    assert len(detail["sessions"]) == 2
    assert client.get(f"/api/cooks/{three_id}").status_code == 404


def test_merge_applies_the_other_fields_first(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    two = full_cook(db_session, user, cooking_time_min=1440)
    three = full_cook(db_session, user, cooking_time_min=2160)
    make_session(db_session, three, day=date(2026, 11, 20))
    body = client.patch(
        f"/api/cooks/{three.id}",
        json={"cooking_time_min": 1440, "merge": True, "name": "Weekend", "favorite": True},
    ).json()
    assert body["id"] == str(two.id)
    assert body["name"] == "Weekend"
    assert body["favorite"] is True


def test_merge_without_a_clash_just_edits(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = full_cook(db_session, user)
    body = client.patch(f"/api/cooks/{cook.id}", json={"cooking_time_min": 5, "merge": True}).json()
    assert body["id"] == str(cook.id)
    assert body["cooking_time_min"] == 5


def test_cut_change_into_a_clash_is_409(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    target = full_cook(db_session, user, cut_id=BRISKET)
    cook = full_cook(db_session, user)
    response = client.patch(f"/api/cooks/{cook.id}", json={"cut_id": BRISKET})
    assert response.status_code == 409
    assert response.json()["same_cook_id"] == str(target.id)
    assert response.json()["same_cook_number"] == 1
    assert client.get(f"/api/cooks/{cook.id}").json()["cut"]["id"] != BRISKET


def test_cut_change_merge(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    target = full_cook(db_session, user, cut_id=BRISKET)
    cook = full_cook(db_session, user)
    target_id, cook_id = target.id, cook.id
    body = client.patch(f"/api/cooks/{cook_id}", json={"cut_id": BRISKET, "merge": True}).json()
    assert body["id"] == str(target_id)
    assert body["session_count"] == 2
    assert client.get(f"/api/cooks/{cook_id}").status_code == 404


def test_stores_favorite(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user)
    assert client.patch(f"/api/cooks/{cook.id}", json={"favorite": True}).json()["favorite"]


def test_recomputes_search_columns(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = full_cook(db_session, user)
    client.patch(
        f"/api/cooks/{cook.id}", json={"name": "Già Pronto", "notes": "Dolce", "method": "Oven"}
    )
    db_session.refresh(cook)
    assert (cook.name_search, cook.notes_search) == ("giapronto", "dolce")
    assert (cook.method_key, cook.method_search) == ("oven", "oven")


def test_last_cooked_422(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user)
    response = client.patch(f"/api/cooks/{cook.id}", json={"last_cooked": "2026-11-16"})
    assert response.status_code == 422


@pytest.mark.parametrize("field", ["rating", "weight_kg"])
def test_session_fields_are_refused(client: TestClient, db_session: DbSession, field):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user)
    response = client.patch(f"/api/cooks/{cook.id}", json={field: 3})
    assert response.status_code == 422


def test_method_spelling_excludes_self(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = full_cook(db_session, user, method="Smoker")
    body = client.patch(f"/api/cooks/{cook.id}", json={"method": "smoker"}).json()
    assert body["method"] == "smoker"


def test_answers_what_is_stored(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = full_cook(db_session, user)
    patched = client.patch(f"/api/cooks/{cook.id}", json={"cooking_temperature_c": 107.225}).json()
    read = client.get(f"/api/cooks/{cook.id}").json()
    assert patched["cooking_temperature_c"] == 107.23
    assert patched == {k: v for k, v in read.items() if k != "sessions"}


def test_notes_with_nul_is_422(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user)
    response = client.patch(f"/api/cooks/{cook.id}", json={"notes": "a\u0000b"})
    assert response.status_code == 422
    assert error_fields(response) == ["notes"]
