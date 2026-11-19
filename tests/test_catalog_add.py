import threading
from datetime import UTC, datetime

from accounts_factory import make_user
from catalog_factory import signed_in
from fastapi.testclient import TestClient
from sqlalchemy import Engine, delete, select
from sqlalchemy.orm import Session as DbSession

from low_and_slow_be.accounts.models import User
from low_and_slow_be.catalog import service
from low_and_slow_be.catalog.models import NameKey


def add_animal(client: TestClient, name: str):
    return client.post("/api/catalog/animals", json={"name": name})


def add_cut(client: TestClient, chart_id: str, name: str):
    return client.post(f"/api/catalog/charts/{chart_id}/cuts", json={"name": name})


def test_add_animal(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    response = add_animal(client, "Cinghiale")
    assert response.status_code == 201
    body = response.json()
    assert body["names"] == {"it": "Cinghiale", "en": "Cinghiale"}
    assert body["custom"] is True
    assert len(body["charts"]) == 1
    assert body["charts"][0]["style"] is None
    chart = client.get(f"/api/catalog/charts/{body['charts'][0]['id']}").json()
    assert chart["cuts"] == []
    assert chart["animal"]["id"] == body["id"]


def test_add_animal_writes_name_keys(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    animal_id = add_animal(client, "Cinghiale").json()["id"]
    keys = db_session.scalars(select(NameKey.name_key).where(NameKey.animal_id == animal_id))
    assert list(keys) == ["cinghiale"]


def test_animal_name_is_trimmed(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    body = add_animal(client, "  Cinghiale ").json()
    assert body["names"] == {"it": "Cinghiale", "en": "Cinghiale"}


def test_custom_animal_listed_last_and_only_for_its_user(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    animal_id = add_animal(client, "Cinghiale").json()["id"]
    assert client.get("/api/catalog/animals").json()[-1]["id"] == animal_id
    signed_in(client, db_session, "b")
    ids = [a["id"] for a in client.get("/api/catalog/animals").json()]
    assert animal_id not in ids


def test_animal_duplicate_of_catalog_english_name(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    response = add_animal(client, "Beef")
    assert response.status_code == 409
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["existing"] == {"kind": "animal", "id": "beef"}


def test_animal_duplicate_of_own_addition(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    animal_id = add_animal(client, "Cinghiale").json()["id"]
    response = add_animal(client, "cin ghiale")
    assert response.status_code == 409
    assert response.json()["existing"] == {"kind": "animal", "id": animal_id}


def test_other_users_animal_is_not_a_duplicate(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "b")
    add_animal(client, "Cinghiale")
    signed_in(client, db_session, "a")
    assert add_animal(client, "Cinghiale").status_code == 201


def test_blank_animal_name_is_422(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    assert add_animal(client, "   ").status_code == 422


def test_add_cut_to_catalog_chart(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    response = add_cut(client, "beef-american", "Spider steak")
    assert response.status_code == 201
    body = response.json()
    assert body["number"] == 32
    assert body["has_area"] is False
    assert body["custom"] is True
    assert body["names"] == {"it": "Spider steak", "en": "Spider steak"}
    assert body["synonyms"] == {"it": [], "en": []}
    assert body["parts"] == []
    assert body["chart"]["id"] == "beef-american"
    assert body["chart"]["animal"]["id"] == "beef"
    assert body["chart"]["style"]["id"] == "american"
    keys = db_session.scalars(select(NameKey).where(NameKey.cut_id == body["id"])).all()
    assert [(k.name_key, k.chart_id) for k in keys] == [("spidersteak", "beef-american")]


def test_numbers_keep_growing(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    assert add_cut(client, "beef-american", "Spider steak").json()["number"] == 32
    assert add_cut(client, "beef-american", "Bavette").json()["number"] == 33


def test_same_cut_name_in_another_chart(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    assert add_cut(client, "beef-american", "Spider steak").status_code == 201
    assert add_cut(client, "beef-italian", "Spider steak").status_code == 201


def test_cut_duplicate_of_own_addition(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    cut_id = add_cut(client, "beef-american", "Spider steak").json()["id"]
    response = add_cut(client, "beef-american", "SPIDER  STEAK")
    assert response.status_code == 409
    assert response.json()["existing"] == {"kind": "cut", "id": cut_id}


def test_cut_duplicate_of_catalog_synonym(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    response = add_cut(client, "beef-american", "picanha")
    assert response.status_code == 409
    assert response.json()["existing"] == {"kind": "cut", "id": "beef-american-14"}


def test_cut_duplicate_of_catalog_english_name(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    response = add_cut(client, "beef-italian", "brisket ")
    assert response.status_code == 409
    body = response.json()
    assert body["status"] == 409
    assert body["existing"] == {"kind": "cut", "id": "beef-italian-7"}


def test_first_cut_of_custom_animal_is_1(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    chart_id = add_animal(client, "Cinghiale").json()["charts"][0]["id"]
    response = add_cut(client, chart_id, "Coscia")
    assert response.status_code == 201
    assert response.json()["number"] == 1
    assert response.json()["chart"]["style"] is None


def test_cut_on_another_users_chart_is_404(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "b")
    chart_id = add_animal(client, "Cinghiale").json()["charts"][0]["id"]
    signed_in(client, db_session, "a")
    response = add_cut(client, chart_id, "Coscia")
    assert response.status_code == 404
    assert response.headers["content-type"] == "application/problem+json"


def test_cut_on_unknown_chart_is_404(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    assert add_cut(client, "nope", "Coscia").status_code == 404


def test_blank_cut_name_is_422(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    assert add_cut(client, "beef-american", "   ").status_code == 422


def test_too_long_cut_name_is_422(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    assert add_cut(client, "beef-american", "x" * 61).status_code == 422


def test_another_user_reading_a_custom_cut_is_404(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "b")
    cut_id = add_cut(client, "beef-american", "Spider steak").json()["id"]
    assert client.get(f"/api/catalog/cuts/{cut_id}").status_code == 200
    signed_in(client, db_session, "a")
    assert client.get(f"/api/catalog/cuts/{cut_id}").status_code == 404
    cuts = client.get("/api/catalog/charts/beef-american").json()["cuts"]
    assert cut_id not in [c["id"] for c in cuts]


def test_concurrent_adds_get_different_numbers(db_engine: Engine):
    with DbSession(db_engine) as setup:
        user = make_user(setup, now=datetime.now(UTC), subject="concurrent-adds")
        setup.commit()
        user_id = user.id
    try:
        first = DbSession(db_engine)
        second = DbSession(db_engine)
        try:
            owner = first.get(User, user_id)
            a = service.add_cut(first, owner, "beef-american", "Spider steak")
            result: dict = {}

            def other() -> None:
                result["cut"] = service.add_cut(
                    second, second.get(User, user_id), "beef-american", "Bavette"
                )
                second.commit()

            thread = threading.Thread(target=other)
            thread.start()
            thread.join(timeout=0.5)
            # The second add waits on the counter row the first one holds.
            assert thread.is_alive()
            first.commit()
            thread.join(timeout=10)
            assert not thread.is_alive()
            assert {a.number, result["cut"].number} == {32, 33}
        finally:
            first.close()
            second.close()
    finally:
        with DbSession(db_engine) as cleanup:
            cleanup.execute(delete(User).where(User.id == user_id))
            cleanup.commit()


def test_nul_in_names_is_422(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    assert add_animal(client, "a\u0000b").status_code == 422
    assert add_cut(client, "beef-american", "a\u0000b").status_code == 422
    assert add_animal(client, "a\tb").status_code == 422


def test_nul_in_search_is_422(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    assert client.get("/api/catalog/search?q=%00").status_code == 422


def test_malformed_path_ids_are_404_problem_details(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    for bad in ("a%00b", "a_b", "a.b", "x" * 65, "a%09b"):
        for path in ("charts", "cuts"):
            response = client.get(f"/api/catalog/{path}/{bad}")
            assert response.status_code == 404, (path, bad)
            assert response.headers["content-type"].startswith("application/problem+json")
        assert client.patch(f"/api/catalog/animals/{bad}", json={"name": "x"}).status_code == 404
        assert client.patch(f"/api/catalog/cuts/{bad}", json={"name": "x"}).status_code == 404
        assert client.delete(f"/api/catalog/animals/{bad}").status_code == 404
        assert client.delete(f"/api/catalog/cuts/{bad}").status_code == 404
        assert client.post(f"/api/catalog/charts/{bad}/cuts", json={"name": "x"}).status_code == 404


def test_duplicate_tie_break_prefers_lowest_cut_number(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    response = add_cut(client, "beef-italian", "fracosta")
    assert response.status_code == 409
    assert response.json()["existing"]["id"] == "beef-italian-5"
