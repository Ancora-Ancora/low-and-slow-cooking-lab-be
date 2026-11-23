from datetime import UTC, datetime

from accounts_factory import make_user
from catalog_factory import add_custom_animal, add_custom_cut, signed_in
from cooks_factory import make_cook
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as DbSession

from low_and_slow_be.catalog import repository

BASE = "/api/catalog"


def test_delete_cut_used_by_cooks_is_409(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    animal = add_custom_animal(db_session, user, "Goat")
    cut = add_custom_cut(db_session, user, animal, "Shoulder")
    make_cook(db_session, user, cut_id=cut.id)
    make_cook(db_session, user, cut_id=cut.id)
    db_session.commit()

    response = client.delete(f"{BASE}/cuts/{cut.id}")

    assert response.status_code == 409
    assert response.json()["cooks_in_use"] == 2
    assert client.get(f"{BASE}/cuts/{cut.id}").status_code == 200


def test_delete_animal_with_a_cut_used_by_a_cook_is_409(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    animal = add_custom_animal(db_session, user, "Goat")
    cut = add_custom_cut(db_session, user, animal, "Shoulder")
    add_custom_cut(db_session, user, animal, "Leg", number=2)
    make_cook(db_session, user, cut_id=cut.id)
    db_session.commit()

    response = client.delete(f"{BASE}/animals/{animal.id}")

    assert response.status_code == 409
    assert response.json()["cooks_in_use"] == 1
    assert animal.id in [a["id"] for a in client.get(f"{BASE}/animals").json()]
    assert client.get(f"{BASE}/charts/{animal.id}").status_code == 200
    assert client.get(f"{BASE}/cuts/{cut.id}").status_code == 200


def test_delete_unused_cut_still_works(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    animal = add_custom_animal(db_session, user, "Goat")
    cut = add_custom_cut(db_session, user, animal, "Shoulder")
    db_session.commit()

    assert client.delete(f"{BASE}/cuts/{cut.id}").status_code == 204


def test_duplicate_conflict_has_no_cooks_in_use(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    assert client.post(f"{BASE}/animals", json={"name": "Goat"}).status_code == 201

    response = client.post(f"{BASE}/animals", json={"name": "Goat"})

    assert response.status_code == 409
    assert "cooks_in_use" not in response.json()


def test_openapi_declares_the_in_use_409_on_deletes(app_client: TestClient):
    paths = app_client.app.openapi()["paths"]
    for path in ("/api/catalog/cuts/{cut_id}", "/api/catalog/animals/{animal_id}"):
        assert "409" in paths[path]["delete"]["responses"], path


def test_repository_lists_the_cut_ids_of_an_animal(db_session: DbSession):
    user = make_user(db_session, now=datetime.now(UTC), subject="cut-ids")
    goat = add_custom_animal(db_session, user, "Goat")
    other = add_custom_animal(db_session, user, "Deer")
    shoulder = add_custom_cut(db_session, user, goat, "Shoulder")
    leg = add_custom_cut(db_session, user, goat, "Leg", number=2)
    add_custom_cut(db_session, user, other, "Loin")

    assert sorted(repository.cut_ids_of_animal(db_session, goat.id)) == sorted(
        [shoulder.id, leg.id]
    )
