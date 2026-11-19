from sqlalchemy.orm import Session

from low_and_slow_be.catalog.export import CATALOG_PATH, render


def test_catalog_json_matches_migrations(db_session: Session):
    assert render(db_session) == CATALOG_PATH.read_text(), (
        "catalog.json is stale: run uv run python -m low_and_slow_be.catalog.export"
    )
