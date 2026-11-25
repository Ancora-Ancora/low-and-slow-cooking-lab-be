"""Pin the shape of the CI workflow (no database needed)."""

from pathlib import Path

import yaml

WORKFLOW = Path(__file__).resolve().parent.parent / ".github" / "workflows" / "ci.yml"


def _load() -> dict:
    return yaml.safe_load(WORKFLOW.read_text())


def _job() -> dict:
    return _load()["jobs"]["checks"]


def test_triggers():
    # PyYAML parses the bare key `on` as the boolean True.
    on = _load()[True]
    assert set(on) == {"pull_request", "push", "workflow_dispatch"}
    assert on["pull_request"]["branches"] == ["develop"]
    assert on["push"] == {"branches": ["develop"]}


def test_concurrency_cancels_only_pull_requests():
    assert _load()["concurrency"] == {
        "group": "ci-${{ github.event.pull_request.number || github.ref }}",
        "cancel-in-progress": "${{ github.event_name == 'pull_request' }}",
    }


def test_job_runner_limit_permissions():
    wf = _load()
    assert wf["permissions"] == {"contents": "read"}
    assert list(wf["jobs"]) == ["checks"]
    job = _job()
    assert job["runs-on"] == "ubuntu-24.04"
    assert job["timeout-minutes"] == 15
    assert all("continue-on-error" not in step for step in job["steps"])


def test_postgres_service():
    job = _job()
    postgres = job["services"]["postgres"]
    assert postgres["image"] == "postgres:18.1"
    assert postgres["env"] == {
        "POSTGRES_USER": "low_and_slow",
        "POSTGRES_PASSWORD": "low_and_slow",
        "POSTGRES_DB": "low-and-slow-cooking-lab-test",
    }
    assert postgres["ports"] == ["5432:5432"]
    assert "pg_isready" in postgres["options"]
    env = job["env"]
    assert env["TEST_DATABASE_URL"] == (
        "postgresql+psycopg://low_and_slow:low_and_slow@localhost:5432/"
        "low-and-slow-cooking-lab-test"
    )
    # Equal URLs make the suite refuse to run (check_test_database).
    assert env["DATABASE_URL"]
    assert env["DATABASE_URL"] != env["TEST_DATABASE_URL"]


def test_toolchain():
    steps = _job()["steps"]
    assert steps[0]["uses"] == "actions/checkout@v7"
    uv = [s for s in steps if s.get("uses") == "astral-sh/setup-uv@v10.4.0"]
    assert len(uv) == 1
    assert uv[0]["with"]["version"] == "0.13.7"
    assert uv[0]["with"]["enable-cache"] is True


def test_checks_in_order():
    runs = [s["run"] for s in _job()["steps"] if "run" in s]
    assert runs == [
        "uv sync --locked",
        "uv run ruff check",
        "uv run ruff format --check",
        "uv run pytest",
    ]
