import os
import subprocess
import sys

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from conftest import BE_ROOT, alembic_config, check_test_database
from sqlalchemy import Column, Engine, Integer, MetaData, Table, inspect

from low_and_slow_be.core.config import Settings, get_settings
from low_and_slow_be.models import metadata


def _current(conn) -> str | None:
    return MigrationContext.configure(conn).get_current_revision()


def test_upgrade_from_empty_reaches_head(db_engine: Engine):
    with db_engine.begin() as conn:
        config = alembic_config(conn)
        command.downgrade(config, "base")
        command.upgrade(config, "head")
        assert _current(conn) == ScriptDirectory.from_config(config).get_current_head()


def test_upgrade_at_head_changes_nothing(db_engine: Engine):
    with db_engine.begin() as conn:
        config = alembic_config(conn)
        command.upgrade(config, "head")
        revision = _current(conn)
        tables = set(inspect(conn).get_table_names())
        command.upgrade(config, "head")
        assert _current(conn) == revision
        assert set(inspect(conn).get_table_names()) == tables


def test_downgrade_and_upgrade_cycle(db_engine: Engine):
    with db_engine.begin() as conn:
        config = alembic_config(conn)
        command.downgrade(config, "base")
        assert _current(conn) is None
        command.upgrade(config, "head")
        assert _current(conn) == ScriptDirectory.from_config(config).get_current_head()


def test_models_match_migrations(db_engine: Engine):
    with db_engine.connect() as conn:
        assert compare_metadata(MigrationContext.configure(conn), metadata) == []


def test_drift_check_reports_an_extra_table(db_engine: Engine):
    drifted = MetaData()
    for table in metadata.tables.values():
        table.to_metadata(drifted)
    Table("drift_probe", drifted, Column("id", Integer, primary_key=True))
    with db_engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), drifted)
    assert [op[0] for op in diff] == ["add_table"]
    assert diff[0][1].name == "drift_probe"


def test_fixture_refuses_dev_database():
    same = Settings(
        database_url="postgresql+psycopg://a/b", test_database_url="postgresql+psycopg://a/b"
    )
    with pytest.raises(RuntimeError, match="test_database_url.*database_url"):
        check_test_database(same)


@pytest.mark.parametrize(
    "test_url",
    [
        "postgresql+psycopg://u:p@127.0.0.1:5432/dev",
        "postgresql+psycopg://u:p@[::1]/dev",
        "postgresql+psycopg://u:p@localhost/dev",
        "postgresql://other:secret@LOCALHOST:5432/dev",
    ],
)
def test_fixture_refuses_the_dev_database_spelled_differently(test_url: str):
    settings = Settings(
        database_url="postgresql+psycopg://u:p@localhost:5432/dev", test_database_url=test_url
    )
    with pytest.raises(RuntimeError, match="test_database_url.*database_url"):
        check_test_database(settings)


@pytest.mark.parametrize(
    "test_url",
    [
        "postgresql+psycopg://u:p@localhost:5432/dev-test",
        "postgresql+psycopg://u:p@localhost:5433/dev",
        "postgresql+psycopg://u:p@db.example:5432/dev",
    ],
)
def test_fixture_accepts_a_separate_database(test_url: str):
    settings = Settings(
        database_url="postgresql+psycopg://u:p@localhost:5432/dev", test_database_url=test_url
    )
    check_test_database(settings)


def _alembic_cli(*args: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "DATABASE_URL": get_settings().test_database_url, "LOG_LEVEL": "INFO"}
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=BE_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )


def test_cli_upgrade_reports_applied_revisions(db_engine: Engine):
    _alembic_cli("downgrade", "base")
    result = _alembic_cli("upgrade", "head")
    head = ScriptDirectory.from_config(Config(str(BE_ROOT / "alembic.ini"))).get_current_head()
    assert "Running upgrade  -> " in result.stderr
    assert f" -> {head}, " in result.stderr
