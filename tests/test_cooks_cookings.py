from datetime import UTC, datetime

import pytest
from catalog_factory import add_custom_animal, add_custom_cut, signed_in
from cooks_factory import PUNTA_DI_PETTO, make_cook
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from low_and_slow_be.cooks.models import Cook, CookingSession
from low_and_slow_be.core.clock import get_clock

BODY = {
    "cut_id": PUNTA_DI_PETTO,
    "method": "Smoker",
    "cooking_temperature_c": 110,
    "core_temperature_c": 93,
    "cooking_time_min": 600,
    "day": "2026-11-15",
}


def record(client: TestClient, **values):
    body = {**BODY, **values}
    return client.post("/api/cooks/cookings", json={k: v for k, v in body.items() if v != "-"})


def error_fields(response) -> list[str]:
    return [e["loc"][-1] for e in response.json()["errors"]]


def at(client: TestClient, moment: datetime) -> None:
    client.app.dependency_overrides[get_clock] = lambda: lambda: moment


def test_first_cooking_of_a_cut(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    response = record(client, rating=4, weight_kg=2.5, notes="  Juicy ")
    assert response.status_code == 201
    body = response.json()
    assert body["new_cook"] is True
    cook = body["cook"]
    assert cook["number"] == 1
    assert cook["session_count"] == 1
    assert cook["rating"] == 4
    assert cook["last_cooked"] == "2026-11-15"
    assert cook["method"] == "Smoker"
    assert (cook["cooking_temperature_c"], cook["core_temperature_c"]) == (110, 93)
    assert cook["cooking_time_min"] == 600
    assert cook["name"] is None
    assert cook["notes"] is None
    assert cook["favorite"] is False
    assert "weight_kg" not in cook
    assert cook["cut"]["names"]["it"] == "Punta di petto"
    session = body["session"]
    assert (session["day"], session["weight_kg"], session["rating"]) == ("2026-11-15", 2.5, 4)
    assert session["notes"] == "Juicy"
    assert set(session) == {"id", "day", "weight_kg", "rating", "notes", "created_at", "updated_at"}


def test_cooking_again_with_the_same_parameters(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    first = record(client, rating=4).json()
    second = record(client, day="2026-11-16", rating=2, method="smoker").json()
    assert second["new_cook"] is False
    assert second["cook"]["id"] == first["cook"]["id"]
    assert second["cook"]["session_count"] == 2
    assert second["cook"]["rating"] == 3
    assert second["cook"]["last_cooked"] == "2026-11-16"
    assert second["session"]["id"] != first["session"]["id"]


def test_cut_the_user_cannot_see(client: TestClient, db_session: DbSession):
    other = signed_in(client, db_session, "b")
    cut = add_custom_cut(db_session, other, add_custom_animal(db_session, other, "Yak"), "Yak leg")
    signed_in(client, db_session, "a")
    response = record(client, cut_id=cut.id)
    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/problem+json")
    assert error_fields(response) == ["cut_id"]
    assert record(client, cut_id="nope").status_code == 422


def test_cooking_without_a_core_temperature(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    response = record(client, core_temperature_c="-")
    assert response.status_code == 422
    assert error_fields(response) == ["core_temperature_c"]


@pytest.mark.parametrize(
    "field", ["cooking_temperature_c", "core_temperature_c", "cooking_time_min", "day"]
)
def test_required_fields_refuse_absent_and_null(client: TestClient, db_session: DbSession, field):
    signed_in(client, db_session, "a")
    for value in ("-", None):
        response = record(client, **{field: value})
        assert response.status_code == 422
        assert error_fields(response) == [field]


def test_cooking_without_a_method(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    for method in ("-", "  "):
        response = record(client, method=method)
        assert response.status_code == 422
        assert error_fields(response) == ["method"]


def test_method_too_long(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    assert error_fields(record(client, method="x" * 41)) == ["method"]
    assert record(client, method="x" * 40).status_code == 201


def test_session_notes_too_long(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    response = record(client, notes="x" * 10001)
    assert response.status_code == 422
    assert error_fields(response) == ["notes"]
    assert record(client, notes="n" * 10000).status_code == 201


def test_blank_session_notes_are_null(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    assert record(client, notes=" \n ").json()["session"]["notes"] is None


@pytest.mark.parametrize(
    ("values", "field"),
    [
        ({"rating": 6}, "rating"),
        ({"rating": 0}, "rating"),
        ({"rating": 2.5}, "rating"),
        ({"cooking_temperature_c": 500.1}, "cooking_temperature_c"),
        ({"cooking_temperature_c": -1}, "cooking_temperature_c"),
        ({"core_temperature_c": 150.1}, "core_temperature_c"),
        ({"cooking_time_min": 0}, "cooking_time_min"),
        ({"cooking_time_min": 20161}, "cooking_time_min"),
        ({"weight_kg": 0.009}, "weight_kg"),
        ({"weight_kg": 200.5}, "weight_kg"),
        ({"notes": "a\x00b"}, "notes"),
        ({"name": "Sunday"}, "name"),
    ],
)
def test_out_of_range_values(client: TestClient, db_session: DbSession, values, field):
    signed_in(client, db_session, "a")
    response = record(client, **values)
    assert response.status_code == 422
    assert error_fields(response) == [field]


def test_rating_out_of_range(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    assert error_fields(record(client, rating=6)) == ["rating"]
    assert record(client, rating=5).status_code == 201
    assert record(client, rating=1).status_code == 201


def test_session_day_in_the_future(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    at(client, datetime(2026, 11, 19, 23, 30, tzinfo=UTC))
    assert record(client, day="2026-11-20").status_code == 201
    response = record(client, day="2026-11-21")
    assert response.status_code == 422
    assert error_fields(response) == ["day"]


def test_method_with_other_spacing_and_case(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    first = record(client, method="Slow cooker").json()
    again = record(client, method=" slowcooker ", day="2026-11-16").json()
    assert again["new_cook"] is False
    assert again["cook"]["id"] == first["cook"]["id"]
    assert again["cook"]["method"] == "Slow cooker"


def test_hyphen_makes_another_method(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    first = record(client, method="sous-vide").json()
    other = record(client, method="sous vide").json()
    assert other["new_cook"] is True
    assert other["cook"]["id"] != first["cook"]["id"]
    assert other["cook"]["method"] == "sous vide"


def test_method_spelling_is_per_user(client: TestClient, db_session: DbSession):
    other = signed_in(client, db_session, "b")
    make_cook(db_session, other, method="Slow cooker")
    signed_in(client, db_session, "a")
    assert record(client, method="slowcooker").json()["cook"]["method"] == "slowcooker"


def test_earlier_session_does_not_move_last_cooked_back(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    record(client, day="2026-11-15")
    body = record(client, day="2026-10-01").json()
    assert body["cook"]["last_cooked"] == "2026-11-15"
    assert body["cook"]["session_count"] == 2


def test_different_parameters_make_another_cook(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    record(client)
    other = record(client, cooking_time_min=720).json()
    assert other["new_cook"] is True
    assert other["cook"]["number"] == 2


def test_new_cooks_take_the_next_position(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    record(client)
    record(client, cooking_time_min=60)
    positions = db_session.scalars(
        select(Cook.position).where(Cook.owner_id == user.id).order_by(Cook.position)
    ).all()
    assert list(positions) == [1, 2]


def test_recording_answers_what_is_stored(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    body = record(
        client, cooking_temperature_c=107.225, core_temperature_c=55.555, weight_kg=1.2345
    ).json()
    read = client.get(f"/api/cooks/{body['cook']['id']}").json()
    assert body["cook"]["cooking_temperature_c"] == 107.23
    assert body["cook"]["core_temperature_c"] == 55.56
    assert body["session"]["weight_kg"] == 1.235
    assert body["cook"] == {k: v for k, v in read.items() if k != "sessions"}
    assert body["session"] in read["sessions"]


def test_recording_is_stored_as_session_rows(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    record(client, notes="x")
    record(client, day="2026-11-16")
    count = db_session.scalar(
        select(func.count())
        .select_from(CookingSession)
        .join(Cook, Cook.id == CookingSession.cook_id)
        .where(Cook.owner_id == user.id)
    )
    assert count == 2


def test_cook_aggregates_in_the_list_and_the_read(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    cook_id = record(client, rating=5).json()["cook"]["id"]
    record(client, day="2026-11-16", rating=4)
    record(client, day="2026-11-17")
    expected = (4.5, "2026-11-17", 3)
    for cook in (client.get(f"/api/cooks/{cook_id}").json(), client.get("/api/cooks").json()[0]):
        assert (cook["rating"], cook["last_cooked"], cook["session_count"]) == expected


def test_without_a_session_401(client: TestClient):
    assert client.post("/api/cooks/cookings", json=BODY).status_code == 401


def test_removed_endpoints_answer_405_or_404(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    cook = make_cook(db_session, user)
    assert client.post("/api/cooks", json=BODY).status_code == 405
    again = client.post(f"/api/cooks/{cook.id}/cooked-again", json={"day": "2026-11-16"})
    assert again.status_code == 404
