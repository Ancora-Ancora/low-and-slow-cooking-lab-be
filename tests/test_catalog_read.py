from catalog_factory import add_custom_animal, signed_in
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as DbSession


def test_animals_need_a_session(client: TestClient):
    assert client.get("/api/catalog/animals").status_code == 401


def test_animals_catalog_first_then_custom(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    first = add_custom_animal(db_session, user, "Rabbit")
    second = add_custom_animal(db_session, user, "Goat")
    body = client.get("/api/catalog/animals").json()
    assert [a["id"] for a in body[:4]] == ["beef", "pork", "lamb", "chicken"]
    assert [a["id"] for a in body[4:]] == [first.id, second.id]
    assert body[4] == {
        "id": first.id,
        "names": {"it": "Rabbit", "en": "Rabbit"},
        "custom": True,
        "charts": [{"id": first.id, "style": None}],
    }
    assert body[0]["custom"] is False


def test_other_users_animals_are_hidden(client: TestClient, db_session: DbSession):
    other = signed_in(client, db_session, "b")
    animal = add_custom_animal(db_session, other, "Goat")
    signed_in(client, db_session, "a")
    ids = [a["id"] for a in client.get("/api/catalog/animals").json()]
    assert animal.id not in ids
    assert client.get(f"/api/catalog/charts/{animal.id}").status_code == 404


def test_each_animal_has_two_charts(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    for animal in client.get("/api/catalog/animals").json()[:4]:
        assert [c["style"]["id"] for c in animal["charts"]] == ["italian", "american"]
        assert animal["charts"][0]["id"] == f"{animal['id']}-italian"


def test_chart_cuts(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    response = client.get("/api/catalog/charts/chicken-italian")
    assert response.status_code == 200
    body = response.json()
    assert body["animal"]["id"] == "chicken"
    assert body["style"]["id"] == "italian"
    numbers = [c["number"] for c in body["cuts"]]
    assert numbers == sorted(numbers)
    cuts = {c["id"]: c for c in body["cuts"]}
    assert cuts["chicken-italian-7"]["parts"] == ["chicken-italian-5", "chicken-italian-6"]
    assert cuts["chicken-italian-5"]["parts"] == []
    assert cuts["chicken-italian-7"]["custom"] is False


def test_unknown_chart_is_404(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    assert client.get("/api/catalog/charts/nope").status_code == 404


def test_cut_detail(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    response = client.get("/api/catalog/cuts/beef-italian-7")
    assert response.status_code == 200
    body = response.json()
    assert body["number"] == 7
    assert body["names"]["it"] == "Punta di petto"
    assert body["chart"]["animal"]["id"] == "beef"
    assert body["chart"]["style"]["id"] == "italian"
    assert set(body["synonyms"]) == {"it", "en"}


def test_unknown_cut_is_404(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    assert client.get("/api/catalog/cuts/nope").status_code == 404


def test_cut_detail_has_names_and_synonyms(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    body = client.get("/api/catalog/cuts/beef-italian-7").json()
    assert body["names"] == {"it": "Punta di petto", "en": "Point-end brisket"}
    assert body["synonyms"] == {"it": ["petto", "petto grosso"], "en": ["brisket"]}
    assert "brisket" in body["synonyms"]["en"]


def test_chicken_chart_has_area_only_before_first_composite(
    client: TestClient, db_session: DbSession
):
    signed_in(client, db_session, "a")
    cuts = client.get("/api/catalog/charts/chicken-italian").json()["cuts"]
    assert [c["number"] for c in cuts] == list(range(1, 14))  # group order: ascending numbers
    first_composite = next(c["number"] for c in cuts if c["parts"])
    assert first_composite == 7
    for cut in cuts:
        assert cut["has_area"] is (cut["number"] < first_composite), cut["id"]
    assert cuts[-1]["id"] == "chicken-italian-13"  # the whole chicken
    assert cuts[-1]["has_area"] is False
