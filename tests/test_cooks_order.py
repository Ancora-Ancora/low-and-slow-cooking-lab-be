import threading
import uuid
from datetime import UTC, date, datetime

import pytest
from accounts_factory import make_user
from catalog_factory import signed_in
from cooks_factory import make_cook, make_session
from fastapi.testclient import TestClient
from sqlalchemy import Engine, delete, select
from sqlalchemy.orm import Session as DbSession

from low_and_slow_be.accounts.models import User
from low_and_slow_be.cooks import repository, service
from low_and_slow_be.cooks.models import Cook
from low_and_slow_be.cooks.schemas import CookingCreate, CookUpdate
from low_and_slow_be.core.errors import NotFound


def listed(client: TestClient, order: str | None = None) -> list[str]:
    url = "/api/cooks" if order is None else f"/api/cooks?order={order}"
    response = client.get(url)
    assert response.status_code == 200
    return [c["name"] for c in response.json()]


def put_order(client: TestClient, ids: list[str]):
    return client.put("/api/cooks/order", json={"ids": ids})


def test_custom_order_favorites_first(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    make_cook(db_session, user, name="plain-1", position=1)
    make_cook(db_session, user, name="fav-2", position=2, favorite=True)
    make_cook(db_session, user, name="plain-3", position=3)
    make_cook(db_session, user, name="fav-4", position=4, favorite=True)
    assert listed(client) == ["fav-2", "fav-4", "plain-1", "plain-3"]
    assert listed(client, "custom") == ["fav-2", "fav-4", "plain-1", "plain-3"]


def test_rating_order_puts_unrated_cooks_last(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    make_cook(db_session, user, name="unrated", position=1)
    for name, position, rating in (("three", 2, 3), ("five-late", 4, 5), ("five-early", 3, 5)):
        cook = make_cook(db_session, user, name=name, position=position, sessions=0)
        make_session(db_session, cook, rating=rating)
    assert listed(client, "rating") == ["five-early", "five-late", "three", "unrated"]


def test_rating_order_uses_the_average(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    steady = make_cook(db_session, user, name="steady", position=1, sessions=0)
    make_session(db_session, steady, rating=4)
    improving = make_cook(db_session, user, name="improving", position=2, sessions=0)
    make_session(db_session, improving, day=date(2026, 1, 1), rating=5)
    make_session(db_session, improving, day=date(2026, 2, 1), rating=3)
    assert listed(client, "rating") == ["steady", "improving"]  # 4.0 and 4.0: custom order
    make_session(db_session, improving, day=date(2026, 3, 1), rating=5)
    make_session(db_session, improving, day=date(2026, 4, 1), rating=None)  # unrated: ignored
    assert listed(client, "rating") == ["improving", "steady"]  # 4.33 over 4.0


def test_last_cooked_order_uses_the_latest_session(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    once = make_cook(db_session, user, name="once", position=1, sessions=0)
    make_session(db_session, once, day=date(2026, 6, 1))
    again = make_cook(db_session, user, name="again", position=2, sessions=0)
    make_session(db_session, again, day=date(2026, 1, 1))
    make_session(db_session, again, day=date(2026, 9, 1))
    assert listed(client, "last_cooked") == ["again", "once"]


def test_last_cooked_order(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    for name, position, day in (
        ("old", 1, date(2026, 1, 1)),
        ("new", 2, date(2026, 11, 1)),
        ("same-b", 4, date(2026, 5, 1)),
        ("same-a", 3, date(2026, 5, 1)),
    ):
        cook = make_cook(db_session, user, name=name, position=position, sessions=0)
        make_session(db_session, cook, day=day)
    assert listed(client, "last_cooked") == ["new", "same-a", "same-b", "old"]


def test_unknown_order_is_422(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    assert client.get("/api/cooks?order=bogus").status_code == 422


def test_list_shows_only_own_cooks(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    other = make_user(db_session, now=datetime.now(UTC), subject="b")
    make_cook(db_session, user, name="mine")
    make_cook(db_session, other, name="theirs")
    assert listed(client) == ["mine"]


def test_list_without_session_401(client: TestClient):
    response = client.get("/api/cooks")
    assert response.status_code == 401
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json() == {
        "type": "about:blank",
        "title": "Unauthorized",
        "status": 401,
        "detail": "Sign-in required",
    }
    assert client.put("/api/cooks/order", json={"ids": []}).status_code == 401


def create(client: TestClient, cut_id: str, name: str) -> dict:
    # A cooking time per name keeps the cooks apart: the same identity is the same cook.
    response = client.post(
        "/api/cooks/cookings",
        json={
            "cut_id": cut_id,
            "method": "Smoker",
            "cooking_temperature_c": 110,
            "core_temperature_c": 93,
            "cooking_time_min": ord(name[0]),
            "day": "2026-11-15",
        },
    )
    assert response.status_code == 201
    cook = response.json()["cook"]
    return client.patch(f"/api/cooks/{cook['id']}", json={"name": name}).json()


def test_new_cook_last_among_others(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    for name in ("first", "second", "third"):
        create(client, "beef-italian-7", name)
    assert listed(client) == ["first", "second", "third"]


def test_mark_favorite_goes_last_among_favorites(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    a = create(client, "beef-italian-7", "a")
    b = create(client, "beef-italian-7", "b")
    create(client, "beef-italian-7", "c")
    assert client.patch(f"/api/cooks/{b['id']}", json={"favorite": True}).status_code == 200
    assert client.patch(f"/api/cooks/{a['id']}", json={"favorite": True}).status_code == 200
    assert listed(client) == ["b", "a", "c"]
    # Unmarking goes last among the others; sending the same value changes nothing.
    assert client.patch(f"/api/cooks/{b['id']}", json={"favorite": False}).status_code == 200
    assert client.patch(f"/api/cooks/{a['id']}", json={"favorite": True}).status_code == 200
    assert listed(client) == ["a", "c", "b"]


def test_set_order(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    one = make_cook(db_session, user, name="one", position=1)
    two = make_cook(db_session, user, name="two", position=2)
    three = make_cook(db_session, user, name="three", position=3)
    response = put_order(client, [str(three.id), str(one.id), str(two.id)])
    assert response.status_code == 204
    assert listed(client) == ["three", "one", "two"]


def test_set_order_stale_409(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    one = make_cook(db_session, user, name="one", position=1)
    two = make_cook(db_session, user, name="two", position=2)
    other = make_user(db_session, now=datetime.now(UTC), subject="b")
    foreign = make_cook(db_session, other, name="foreign")
    ids = [str(one.id), str(two.id)]
    assert put_order(client, ids[:1]).status_code == 409
    assert put_order(client, [*ids, str(foreign.id)]).status_code == 409
    assert put_order(client, [ids[0], ids[0]]).status_code == 409
    assert put_order(client, [ids[0], "not-an-id"]).status_code == 409
    assert listed(client) == ["one", "two"]


def test_order_of_more_than_1000_ids_is_refused(client: TestClient, db_session: DbSession):
    signed_in(client, db_session, "a")
    response = put_order(client, [str(uuid.uuid4()) for _ in range(1001)])
    assert response.status_code == 422
    assert [e["loc"] for e in response.json()["errors"]] == [["body", "ids"]]


def test_order_with_upper_case_ids_is_accepted(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    one = make_cook(db_session, user, name="one", position=1)
    two = make_cook(db_session, user, name="two", position=2)
    response = put_order(client, [str(two.id).upper(), str(one.id).upper()])
    assert response.status_code == 204
    assert listed(client, "custom") == ["two", "one"]


def test_order_with_a_malformed_id_is_a_conflict(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    one = make_cook(db_session, user, name="one", position=1)
    make_cook(db_session, user, name="two", position=2)
    assert put_order(client, [str(one.id), "not-a-uuid"]).status_code == 409


def test_set_order_favorite_after_other_422(client: TestClient, db_session: DbSession):
    user = signed_in(client, db_session, "a")
    plain = make_cook(db_session, user, name="plain", position=1)
    fav = make_cook(db_session, user, name="fav", position=2, favorite=True)
    response = put_order(client, [str(plain.id), str(fav.id)])
    assert response.status_code == 422
    assert [e["loc"] for e in response.json()["errors"]] == [["body", "ids"]]
    assert put_order(client, [str(fav.id), str(plain.id)]).status_code == 204


def test_concurrent_set_order(db_engine: Engine):
    with DbSession(db_engine) as setup:
        user = make_user(setup, now=datetime.now(UTC), subject="concurrent-order")
        ids = [str(make_cook(setup, user, name=f"c{i}", position=i).id) for i in range(1, 5)]
        setup.commit()
        user_id = user.id
    try:
        first = DbSession(db_engine)
        second = DbSession(db_engine)
        try:
            service.set_order(first, first.get(User, user_id), ids[::-1])

            def other() -> None:
                service.set_order(second, second.get(User, user_id), ids[1:] + ids[:1])
                second.commit()

            thread = threading.Thread(target=other)
            thread.start()
            thread.join(timeout=0.5)
            # The second reorder waits on the user row the first one holds.
            assert thread.is_alive()
            first.commit()
            thread.join(timeout=10)
            assert not thread.is_alive()
        finally:
            first.close()
            second.close()
        with DbSession(db_engine) as check:
            rows = check.execute(
                select(Cook.id, Cook.position).where(Cook.owner_id == user_id)
            ).all()
            assert sorted(p for _, p in rows) == [1, 2, 3, 4]
            # The second order ran last, so it wins as a whole.
            by_position = [str(i) for i, _ in sorted(rows, key=lambda r: r[1])]
            assert by_position == ids[1:] + ids[:1]
    finally:
        with DbSession(db_engine) as cleanup:
            cleanup.execute(delete(User).where(User.id == user_id))
            cleanup.commit()


def test_concurrent_favorite_toggle_compares_after_lock(db_engine: Engine):
    with DbSession(db_engine) as setup:
        user = make_user(setup, now=datetime.now(UTC), subject="concurrent-favorite")
        cook = make_cook(setup, user, name="a", position=1)
        make_cook(setup, user, name="b", position=2)
        setup.commit()
        user_id, cook_id = user.id, str(cook.id)
    try:
        first = DbSession(db_engine)
        second = DbSession(db_engine)
        try:
            service.update_cook(first, first.get(User, user_id), cook_id, CookUpdate(favorite=True))

            def other() -> None:
                # Reads the cook as not favorite, then waits on the user row.
                service.update_cook(
                    second, second.get(User, user_id), cook_id, CookUpdate(favorite=True)
                )
                second.commit()

            thread = threading.Thread(target=other)
            thread.start()
            thread.join(timeout=0.5)
            assert thread.is_alive()
            first.commit()
            thread.join(timeout=10)
            assert not thread.is_alive()
        finally:
            first.close()
            second.close()
        with DbSession(db_engine) as check:
            row = check.get(Cook, uuid.UUID(cook_id))
            # The second toggle saw the first one's favorite and changed nothing.
            assert row.favorite is True
            assert row.position == 3
    finally:
        with DbSession(db_engine) as cleanup:
            cleanup.execute(delete(User).where(User.id == user_id))
            cleanup.commit()


def test_concurrent_method_spellings_converge(db_engine: Engine):
    with DbSession(db_engine) as setup:
        user = make_user(setup, now=datetime.now(UTC), subject="concurrent-method")
        cook = make_cook(
            setup,
            user,
            name="edited",
            position=1,
            method="oven",
            method_key="oven",
            cooking_temperature_c=100,
            core_temperature_c=90,
            cooking_time_min=30,
        )
        setup.commit()
        user_id, cook_id = user.id, str(cook.id)
    try:
        first = DbSession(db_engine)
        second = DbSession(db_engine)
        try:
            today = datetime.now(UTC).date()
            body = CookingCreate(
                cut_id="beef-italian-7",
                method="Smoker",
                cooking_temperature_c=110,
                core_temperature_c=93,
                cooking_time_min=600,
                day=today,
            )
            service.record_cooking(first, first.get(User, user_id), body, today)

            def other() -> None:
                # Another spelling of the same new key: it must wait for the create, then follow it.
                service.update_cook(
                    second, second.get(User, user_id), cook_id, CookUpdate(method="smoker")
                )
                second.commit()

            thread = threading.Thread(target=other)
            thread.start()
            thread.join(timeout=0.5)
            assert thread.is_alive()
            first.commit()
            thread.join(timeout=10)
            assert not thread.is_alive()
        finally:
            first.close()
            second.close()
        with DbSession(db_engine) as check:
            spellings = check.scalars(select(Cook.method).where(Cook.owner_id == user_id)).all()
            assert sorted(spellings) == ["Smoker", "Smoker"]
    finally:
        with DbSession(db_engine) as cleanup:
            cleanup.execute(delete(User).where(User.id == user_id))
            cleanup.commit()


def test_repository_sets_positions_in_list_order(db_session: DbSession):
    user = make_user(db_session, now=datetime.now(UTC), subject="positions")
    a = make_cook(db_session, user, name="a", position=1)
    b = make_cook(db_session, user, name="b", position=2)
    c = make_cook(db_session, user, name="c", position=3)

    repository.set_positions(db_session, [c.id, a.id, b.id])

    db_session.expire_all()
    assert [db_session.get(Cook, i).position for i in (a.id, b.id, c.id)] == [2, 3, 1]


def test_edit_of_a_cook_deleted_while_waiting_is_not_found(db_engine: Engine):
    with DbSession(db_engine) as setup:
        user = make_user(setup, now=datetime.now(UTC), subject="concurrent-delete")
        cook = make_cook(setup, user, name="gone", position=1)
        setup.commit()
        user_id, cook_id = user.id, str(cook.id)
    try:
        first = DbSession(db_engine)
        second = DbSession(db_engine)
        raised: list[BaseException] = []
        try:
            repository.lock_user(first, user_id)
            service.delete_cook(first, first.get(User, user_id), cook_id)

            def other() -> None:
                # Reads the cook (the delete is not committed yet), then waits on the user row.
                try:
                    service.update_cook(
                        second, second.get(User, user_id), cook_id, CookUpdate(method="oven")
                    )
                except BaseException as error:  # noqa: BLE001 - the test inspects it
                    raised.append(error)

            thread = threading.Thread(target=other)
            thread.start()
            thread.join(timeout=0.5)
            assert thread.is_alive()
            first.commit()
            thread.join(timeout=10)
            assert not thread.is_alive()
        finally:
            first.close()
            second.close()
        assert [type(e) for e in raised] == [NotFound]
    finally:
        with DbSession(db_engine) as cleanup:
            cleanup.execute(delete(User).where(User.id == user_id))
            cleanup.commit()


def _patch_notes(db: DbSession, user: User, cook_id: str) -> None:
    service.update_cook(db, user, cook_id, CookUpdate(notes="later"))


@pytest.mark.parametrize("write", [_patch_notes])
def test_unlocked_write_of_a_cook_deleted_meanwhile_is_not_found(db_engine: Engine, write):
    with DbSession(db_engine) as setup:
        user = make_user(setup, now=datetime.now(UTC), subject=f"delete-{write.__name__}")
        cook = make_cook(setup, user, name="gone", position=1)
        setup.commit()
        user_id, cook_id = user.id, str(cook.id)
    try:
        first = DbSession(db_engine)
        second = DbSession(db_engine)
        raised: list[BaseException] = []
        try:
            service.delete_cook(first, first.get(User, user_id), cook_id)

            def other() -> None:
                # Reads the cook (the delete is not committed yet), then waits on its row.
                try:
                    write(second, second.get(User, user_id), cook_id)
                except BaseException as error:  # noqa: BLE001 - the test inspects it
                    raised.append(error)

            thread = threading.Thread(target=other)
            thread.start()
            thread.join(timeout=0.5)
            assert thread.is_alive()
            first.commit()
            thread.join(timeout=10)
            assert not thread.is_alive()
        finally:
            first.close()
            second.close()
        assert [type(e) for e in raised] == [NotFound]
    finally:
        with DbSession(db_engine) as cleanup:
            cleanup.execute(delete(User).where(User.id == user_id))
            cleanup.commit()


def test_delete_of_a_cook_waits_for_the_user_lock(db_engine: Engine):
    """Writers that add to a cook hold the user lock; a delete must queue behind them."""
    with DbSession(db_engine) as setup:
        user = make_user(setup, now=datetime.now(UTC), subject="delete-takes-lock")
        cook = make_cook(setup, user, name="kept", position=1)
        setup.commit()
        user_id, cook_id = user.id, str(cook.id)
    try:
        first = DbSession(db_engine)
        second = DbSession(db_engine)
        raised: list[BaseException] = []
        try:
            repository.lock_user(first, user_id)

            def other() -> None:
                try:
                    service.delete_cook(second, second.get(User, user_id), cook_id)
                    second.commit()
                except BaseException as error:  # noqa: BLE001 - the test inspects it
                    raised.append(error)

            thread = threading.Thread(target=other)
            thread.start()
            thread.join(timeout=0.5)
            assert thread.is_alive()
            first.commit()
            thread.join(timeout=10)
            assert not thread.is_alive()
        finally:
            first.close()
            second.close()
        assert raised == []
    finally:
        with DbSession(db_engine) as cleanup:
            cleanup.execute(delete(User).where(User.id == user_id))
            cleanup.commit()
