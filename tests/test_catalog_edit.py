import threading
from datetime import UTC, datetime

from accounts_factory import make_user
from catalog_factory import signed_in
from fastapi.testclient import TestClient
from sqlalchemy import Engine, delete, select
from sqlalchemy.orm import Session as DbSession

from low_and_slow_be.accounts.models import User
from low_and_slow_be.catalog import repository, service
from low_and_slow_be.catalog.models import (
    Animal,
    ButcherChart,
    CustomCutCounter,
    Cut,
    NameKey,
)

BASE = "/api/catalog"


def add_animal(client: TestClient, name: str):
    return client.post(f"{BASE}/animals", json={"name": name})


def add_cut(client: TestClient, chart_id: str, name: str):
    return client.post(f"{BASE}/charts/{chart_id}/cuts", json={"name": name})


def rename_cut(client: TestClient, cut_id: str, name: str):
    return client.patch(f"{BASE}/cuts/{cut_id}", json={"name": name})


def rename_animal(client: TestClient, animal_id: str, name: str):
    return client.patch(f"{BASE}/animals/{animal_id}", json={"name": name})


def test_rename_cut_keeps_number_and_replaces_name_keys(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    cut_id = add_cut(client, "beef-american", "Spidr steak").json()["id"]
    response = rename_cut(client, cut_id, " Spider steak ")
    assert response.status_code == 200
    body = response.json()
    assert body["number"] == 32
    assert body["id"] == cut_id
    assert body["names"] == {"it": "Spider steak", "en": "Spider steak"}
    assert body["chart"]["id"] == "beef-american"
    db_session.expire_all()
    keys = db_session.scalars(select(NameKey).where(NameKey.cut_id == cut_id)).all()
    assert [(k.name_key, k.chart_id) for k in keys] == [("spidersteak", "beef-american")]
    assert client.get(f"{BASE}/cuts/{cut_id}").json()["names"]["en"] == "Spider steak"


def test_rename_cut_to_own_name_in_other_case(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    cut_id = add_cut(client, "beef-american", "Spider steak").json()["id"]
    response = rename_cut(client, cut_id, "SPIDER STEAK")
    assert response.status_code == 200
    assert response.json()["names"]["en"] == "SPIDER STEAK"


def test_rename_cut_to_existing_is_409(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    other = add_cut(client, "beef-american", "Bavette").json()["id"]
    cut_id = add_cut(client, "beef-american", "Spider steak").json()["id"]
    response = rename_cut(client, cut_id, "bavette")
    assert response.status_code == 409
    assert response.json()["existing"] == {"kind": "cut", "id": other}
    assert rename_cut(client, cut_id, "picanha").json()["existing"] == {
        "kind": "cut",
        "id": "beef-american-14",
    }


def test_rename_cut_invalid_name_is_422(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    cut_id = add_cut(client, "beef-american", "Spider steak").json()["id"]
    assert rename_cut(client, cut_id, "  ").status_code == 422


def test_rename_catalog_cut_is_403(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    response = rename_cut(client, "beef-american-14", "Rump cap")
    assert response.status_code == 403
    assert response.headers["content-type"] == "application/problem+json"
    unchanged = client.get(f"{BASE}/cuts/beef-american-14").json()
    assert unchanged["names"]["en"] != "Rump cap"


def test_delete_catalog_cut_is_403(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    assert client.delete(f"{BASE}/cuts/beef-american-14").status_code == 403
    assert client.get(f"{BASE}/cuts/beef-american-14").status_code == 200


def test_catalog_animal_is_403(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    assert rename_animal(client, "beef", "Manzo").status_code == 403
    assert client.delete(f"{BASE}/animals/beef").status_code == 403


def test_other_users_cut_is_404(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "b")
    cut_id = add_cut(client, "beef-american", "Spider steak").json()["id"]
    signed_in(client, db_session, "a")
    assert rename_cut(client, cut_id, "Other").status_code == 404
    assert client.delete(f"{BASE}/cuts/{cut_id}").status_code == 404
    assert rename_cut(client, "nope", "Other").status_code == 404
    db_session.expire_all()
    assert db_session.get(Cut, cut_id).name_en == "Spider steak"


def test_other_users_animal_is_404(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "b")
    animal_id = add_animal(client, "Cinghiale").json()["id"]
    signed_in(client, db_session, "a")
    assert rename_animal(client, animal_id, "Other").status_code == 404
    assert client.delete(f"{BASE}/animals/{animal_id}").status_code == 404


def test_delete_cut_never_reuses_number(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    cut_id = add_cut(client, "beef-american", "Spider steak").json()["id"]
    response = client.delete(f"{BASE}/cuts/{cut_id}")
    assert response.status_code == 204
    assert response.content == b""
    assert client.get(f"{BASE}/cuts/{cut_id}").status_code == 404
    assert add_cut(client, "beef-american", "Bavette").json()["number"] == 33
    # The deleted name is free again.
    assert add_cut(client, "beef-american", "Spider steak").status_code == 201


def test_rename_animal(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    created = add_animal(client, "Cinghale").json()
    response = rename_animal(client, created["id"], "Cinghiale")
    assert response.status_code == 200
    body = response.json()
    assert body["names"] == {"it": "Cinghiale", "en": "Cinghiale"}
    assert body["custom"] is True
    assert body["charts"] == created["charts"]
    db_session.expire_all()
    keys = db_session.scalars(select(NameKey.name_key).where(NameKey.animal_id == created["id"]))
    assert list(keys) == ["cinghiale"]
    assert rename_animal(client, created["id"], "CINGHIALE").status_code == 200


def test_rename_animal_to_existing_is_409(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    other = add_animal(client, "Capra").json()["id"]
    animal_id = add_animal(client, "Cinghiale").json()["id"]
    response = rename_animal(client, animal_id, "capra")
    assert response.status_code == 409
    assert response.json()["existing"] == {"kind": "animal", "id": other}
    assert rename_animal(client, animal_id, "Beef").json()["existing"] == {
        "kind": "animal",
        "id": "beef",
    }
    assert rename_animal(client, animal_id, " ").status_code == 422


def test_delete_animal_removes_chart_and_cuts(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    animal = add_animal(client, "Cinghiale").json()
    chart_id = animal["charts"][0]["id"]
    cut_id = add_cut(client, chart_id, "Coscia").json()["id"]
    assert client.delete(f"{BASE}/animals/{animal['id']}").status_code == 204
    assert client.get(f"{BASE}/charts/{chart_id}").status_code == 404
    assert client.get(f"{BASE}/cuts/{cut_id}").status_code == 404
    assert animal["id"] not in [a["id"] for a in client.get(f"{BASE}/animals").json()]
    db_session.expire_all()
    assert db_session.get(Animal, animal["id"]) is None
    assert db_session.get(ButcherChart, chart_id) is None
    assert db_session.get(Cut, cut_id) is None
    assert not db_session.scalars(select(NameKey).where(NameKey.chart_id == chart_id)).all()
    assert not db_session.scalars(
        select(CustomCutCounter).where(CustomCutCounter.chart_id == chart_id)
    ).all()


def test_deleting_the_user_removes_additions_and_counters(
    client: TestClient, db_session: DbSession
):
    user = signed_in(client, db_session, "a")
    animal = add_animal(client, "Cinghiale").json()
    add_cut(client, animal["charts"][0]["id"], "Coscia")
    add_cut(client, "beef-american", "Spider steak")
    user_id = user.id
    db_session.execute(delete(User).where(User.id == user_id))
    db_session.expire_all()
    for model in (Animal, ButcherChart, Cut, NameKey, CustomCutCounter):
        assert not db_session.scalars(select(model).where(model.owner_id == user_id)).all()


def test_double_submit_same_chart_gives_one_201_and_one_409(db_engine: Engine):
    with DbSession(db_engine) as setup:
        user = make_user(setup, now=datetime.now(UTC), subject="double-submit")
        setup.commit()
        user_id = user.id
    try:
        first = DbSession(db_engine)
        second = DbSession(db_engine)
        try:
            a = service.add_cut(first, first.get(User, user_id), "beef-american", "Spider steak")
            result: dict = {}

            def other() -> None:
                try:
                    service.add_cut(
                        second, second.get(User, user_id), "beef-american", "Spider steak"
                    )
                    second.commit()
                    result["status"] = 201
                except Exception as exc:
                    second.rollback()
                    result["status"] = getattr(exc, "status_code", None)

            thread = threading.Thread(target=other)
            thread.start()
            thread.join(timeout=0.5)
            assert thread.is_alive()
            first.commit()
            thread.join(timeout=10)
            assert not thread.is_alive()
            assert a.number == 32
            assert result["status"] == 409
        finally:
            first.close()
            second.close()
    finally:
        with DbSession(db_engine) as cleanup:
            cleanup.execute(delete(User).where(User.id == user_id))
            cleanup.commit()


def test_duplicate_lookup_prefers_the_catalog_row(db_session: DbSession):
    user = make_user(db_session, now=datetime.now(UTC), subject="prefer-catalog")
    own = Animal(
        id="aaa-animal",
        owner_id=user.id,
        name_it="Zebra",
        name_en="Zebra",
        position=None,
        created_at=datetime.now(UTC),
    )
    db_session.add(own)
    db_session.flush()
    # An own row sorting before the catalog one with the same name_key: the catalog id wins.
    db_session.add(NameKey(animal_id=own.id, owner_id=user.id, name_key="beef", search_key="beef"))
    db_session.flush()
    assert repository.find_duplicate_animal(db_session, user.id, "beef") == "beef"
    db_session.add(
        Cut(
            id="aaa-own",
            chart_id="beef-american",
            owner_id=user.id,
            number=900,
            name_it="x",
            name_en="x",
            has_area=False,
            created_at=datetime.now(UTC),
        )
    )
    db_session.flush()
    db_session.add(
        NameKey(
            cut_id="aaa-own",
            chart_id="beef-american",
            owner_id=user.id,
            name_key="picanha",
            search_key="picanha",
        )
    )
    db_session.flush()
    assert (
        repository.find_duplicate_cut(db_session, user.id, "beef-american", "picanha")
        == "beef-american-14"
    )
