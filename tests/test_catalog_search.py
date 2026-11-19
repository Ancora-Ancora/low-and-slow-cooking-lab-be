from catalog_factory import signed_in
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as DbSession

SEARCH = "/api/catalog/search"


def add_animal(client: TestClient, name: str):
    return client.post("/api/catalog/animals", json={"name": name})


def test_search_needs_a_session(client: TestClient):
    assert client.get(SEARCH, params={"q": "brisket"}).status_code == 401


def test_search_finds_cut_by_english_synonym(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    body = client.get(SEARCH, params={"q": "brisket"}).json()
    ids = [c["id"] for c in body["cuts"]]
    assert "beef-italian-7" in ids
    cut = next(c for c in body["cuts"] if c["id"] == "beef-italian-7")
    assert cut["chart"]["animal"]["id"] == "beef"


def test_search_ignores_case_and_accents(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    body = client.get(SEARCH, params={"q": "PÉTTO"}).json()
    assert "beef-italian-7" in [c["id"] for c in body["cuts"]]


def test_search_animals_come_first_in_catalog_order(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    body = client.get(SEARCH, params={"q": "manzo"}).json()
    assert body["animals"][0]["id"] == "beef"
    assert set(body) == {"exact", "animals", "cuts"}


def test_search_hides_other_users_additions(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "b")
    add_animal(client, "Spider steak")
    signed_in(client, db_session, "a")
    body = client.get(SEARCH, params={"q": "spider"}).json()
    assert body == {"exact": False, "animals": [], "cuts": []}


def test_search_finds_own_additions(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    animal = add_animal(client, "Pétto di manzo").json()
    chart_id = animal["charts"][0]["id"]
    cut = client.post(f"/api/catalog/charts/{chart_id}/cuts", json={"name": "Zorbo"}).json()
    body = client.get(SEARCH, params={"q": "petto di manzo"}).json()
    assert animal["id"] in [a["id"] for a in body["animals"]]
    assert body["exact"] is False  # exact keeps accents
    assert client.get(SEARCH, params={"q": "PÉTTO di manzo"}).json()["exact"] is True
    body = client.get(SEARCH, params={"q": "zorb"}).json()
    assert [c["id"] for c in body["cuts"]] == [cut["id"]]
    assert body["cuts"][0]["chart"]["animal"]["id"] == animal["id"]


def test_search_hides_other_users_custom_cuts(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "b")
    cut = client.post("/api/catalog/charts/beef-american/cuts", json={"name": "Zorbo"})
    assert cut.status_code == 201
    signed_in(client, db_session, "a")
    body = client.get(SEARCH, params={"q": "zorbo"}).json()
    assert body == {"exact": False, "animals": [], "cuts": []}


def test_search_exact_flag(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    assert client.get(SEARCH, params={"q": "cinghiale"}).json()["exact"] is False
    assert client.get(SEARCH, params={"q": "punta di petto"}).json()["exact"] is True
    assert client.get(SEARCH, params={"q": "  Punta  di Petto "}).json()["exact"] is True
    assert client.get(SEARCH, params={"q": "punta"}).json()["exact"] is False


def test_search_exact_considers_rows_beyond_the_cap(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    for i in range(25):
        add_animal(client, f"Capra {i:02d}")
    add_animal(client, "Capra")
    body = client.get(SEARCH, params={"q": "capra"}).json()
    assert len(body["animals"]) == 20
    assert body["exact"] is True


def test_search_caps_each_kind_at_20(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    for i in range(25):
        add_animal(client, f"Lepre {i:02d}")
    body = client.get(SEARCH, params={"q": "lepre"}).json()
    assert len(body["animals"]) == 20
    assert [a["names"]["it"] for a in body["animals"]] == [f"Lepre {i:02d}" for i in range(20)]
    body = client.get(SEARCH, params={"q": "a"}).json()
    assert len(body["cuts"]) == 20


def test_search_cuts_ordered_by_animal_chart_number(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    cuts = client.get(SEARCH, params={"q": "a"}).json()["cuts"]
    animals = [c["chart"]["animal"]["id"] for c in cuts]
    assert animals == sorted(animals, key=["beef", "pork", "lamb", "chicken"].index)
    beef = [(c["chart"]["id"], c["number"]) for c in cuts if c["chart"]["animal"]["id"] == "beef"]
    assert beef == sorted(beef)


def test_search_escapes_like_wildcards(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    for q in ("50%", "_", "\\", "%"):
        body = client.get(SEARCH, params={"q": q}).json()
        assert body == {"exact": False, "animals": [], "cuts": []}, q
    add_animal(client, "Half 50%")
    body = client.get(SEARCH, params={"q": "50%"}).json()
    assert [a["names"]["it"] for a in body["animals"]] == ["Half 50%"]


def test_search_rejects_bad_length(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    for q in ("", "   ", "x" * 61):
        response = client.get(SEARCH, params={"q": q})
        assert response.status_code == 422, q
        assert response.json()["errors"]
    assert client.get(SEARCH).status_code == 422
    assert client.get(SEARCH, params={"q": "x" * 60}).status_code == 200
    assert client.get(SEARCH, params={"q": "  " + "x" * 60 + "  "}).status_code == 200


def test_search_of_only_combining_marks_finds_nothing(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    body = client.get(SEARCH, params={"q": "́"}).json()
    assert body == {"exact": False, "animals": [], "cuts": []}
