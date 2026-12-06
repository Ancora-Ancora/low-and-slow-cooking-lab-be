import itertools
from datetime import date

from catalog_factory import signed_in
from cooks_factory import BRISKET, PUNTA_DI_PETTO, make_cook, make_session
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as DbSession

# "Pancetta" (Belly) of the Italian pork butcher chart.
PANCETTA = "pork-italian-11"


_cooks = itertools.count(1)


def create(client: TestClient, name=None, notes=None, **values):
    """Record a cooking, then name the new cook; a cooking time of its own keeps cooks apart."""
    body = {
        "cut_id": PUNTA_DI_PETTO,
        "method": "Smoker",
        "cooking_temperature_c": 110,
        "core_temperature_c": 93,
        "cooking_time_min": next(_cooks),
        "day": "2026-11-15",
        **values,
    }
    response = client.post("/api/cooks/cookings", json=body)
    assert response.status_code == 201
    cook = response.json()["cook"]
    response = client.patch(f"/api/cooks/{cook['id']}", json={"name": name, "notes": notes})
    assert response.status_code == 200
    return response.json()


def found(client: TestClient, **params) -> list[str]:
    response = client.get("/api/cooks", params=params)
    assert response.status_code == 200
    return [c["name"] for c in response.json()]


def test_search_by_cut_synonym(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    create(client, name="hit")
    create(client, name="miss", cut_id=PANCETTA)
    assert found(client, q="brisket") == ["hit"]


def test_search_notes_ignores_case_and_accents(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    create(client, name="hit", notes="un'ora di riposo, così è più tenero")
    create(client, name="miss", notes="secco")
    assert found(client, q="PIU TENERO") == ["hit"]


def test_search_in_a_sessions_notes(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    twice = make_cook(db_session, user, name="twice", sessions=0)
    make_session(db_session, twice, notes="Più AFFUMICATO del solito")
    make_session(db_session, twice, day=date(2026, 11, 16), notes="ancora affumicato")
    once = make_cook(db_session, user, name="once", sessions=0)
    make_session(db_session, once, notes="affumicato leggero")
    miss = make_cook(db_session, user, name="miss", sessions=0)
    make_session(db_session, miss, notes="secco")
    assert found(client, q="affumicato") == ["twice", "once"]


def test_search_name_and_method(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    create(client, name="Sunday ribs", method="Oven")
    create(client, name="other", method="Smoker")
    assert found(client, q="sunday") == ["Sunday ribs"]
    assert found(client, q="smok") == ["other"]


def test_search_by_animal_name(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    create(client, name="beef one")
    create(client, name="pork one", cut_id=PANCETTA)
    assert found(client, q="maiale") == ["pork one"]


def test_filter_animal_and_method(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    create(client, name="beef smoker")
    create(client, name="beef oven", method="Oven")
    create(client, name="pork smoker", cut_id=PANCETTA)
    assert found(client, animal="beef", method="smoker") == ["beef smoker"]
    assert found(client, animal="pork") == ["pork smoker"]
    assert sorted(found(client, method=" SMOKER ")) == ["beef smoker", "pork smoker"]


def test_filter_by_cut(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    create(client, name="italian")
    create(client, name="american", cut_id=BRISKET)
    assert found(client, cut=BRISKET) == ["american"]


def test_unknown_filter_ids_empty(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    create(client, name="one")
    assert found(client, animal="nope") == []
    assert found(client, cut="nope") == []
    assert found(client, method="nope") == []


def test_search_percent_is_literal(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    make_cook(db_session, user, name="plain", notes="slow")
    make_cook(db_session, user, name="percent", notes="100% tender")
    make_cook(db_session, user, name="under", notes="a_b")
    assert found(client, q="%") == ["percent"]
    assert found(client, q="_") == ["under"]


def test_search_finds_renamed_custom_cut(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    cut_id = client.post("/api/catalog/charts/beef-american/cuts", json={"name": "Old"}).json()[
        "id"
    ]
    create(client, name="mine", cut_id=cut_id)
    create(client, name="other")
    assert (
        client.patch(f"/api/catalog/cuts/{cut_id}", json={"name": "Spider steak"}).status_code
        == 200
    )
    assert found(client, q="spider") == ["mine"]
    assert found(client, q="old") == []


def test_search_text_validation(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    for bad in ("x" * 61, "   ", "a\x01b"):
        response = client.get("/api/cooks", params={"q": bad})
        assert response.status_code == 422
        assert "q" in str(response.json())


def test_search_text_without_searchable_characters_matches_no_cook(
    client: TestClient, db_session: DbSession
):
    signed_in(client, db_session, "a")
    create(client, name="one")
    assert found(client, q="!!!") == []


def test_search_keeps_requested_order(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    for name, position, rating in (("low", 1, 2), ("high", 2, 5)):
        cook = make_cook(db_session, user, name=name, position=position, sessions=0)
        make_session(db_session, cook, rating=rating)
    assert found(client, q="smoker", order="rating") == ["high", "low"]


def test_facets(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    create(client, name="a", method="Smoker")
    create(client, name="b", method="smoker", cut_id=PANCETTA)
    create(client, name="c", method="Oven")
    create(client, name="d", method="Grill")
    body = client.get("/api/cooks/facets").json()
    assert [a["id"] for a in body["animals"]] == ["beef", "pork"]
    assert body["animals"][0]["names"] == {"it": "Manzo", "en": "Beef"}
    assert body["methods"] == ["Smoker", "Grill", "Oven"]


def test_facets_custom_animals_last_and_other_users_hidden(
    client: TestClient, db_session: DbSession
):
    signed_in(client, db_session, "a")
    animal = client.post("/api/catalog/animals", json={"name": "Goat"}).json()
    cut_id = client.post(
        f"/api/catalog/charts/{animal['charts'][0]['id']}/cuts", json={"name": "Leg"}
    )
    create(client, name="goat", cut_id=cut_id.json()["id"])
    create(client, name="beef")
    body = client.get("/api/cooks/facets").json()
    assert [a["id"] for a in body["animals"]] == ["beef", animal["id"]]
    assert body["animals"][1]["custom"] is True
    signed_in(client, db_session, "b")
    assert client.get("/api/cooks/facets").json() == {"animals": [], "methods": []}


def test_search_combining_mark_only_is_empty(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    create(client, name="one")
    assert found(client, q="\u0301") == []


def test_method_filter_with_control_character_is_empty(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    create(client, name="one")
    assert found(client, method="a\x00b") == []
