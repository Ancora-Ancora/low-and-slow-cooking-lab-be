import json
import logging

import pytest
from fastapi.testclient import TestClient

from low_and_slow_be.core.config import Settings
from low_and_slow_be.core.logging import configure_logging
from low_and_slow_be.main import create_app


@pytest.fixture(autouse=True)
def restore_logging():
    yield
    configure_logging(Settings(_env_file=None))


def make_client() -> TestClient:
    app = create_app()

    @app.get("/api/_test/log")
    def log_from_threadpool():
        logging.getLogger("test").info("hello")
        return {}

    return TestClient(app)


def stderr_lines(capsys) -> list[str]:
    return [line for line in capsys.readouterr().err.splitlines() if line.strip()]


def test_json_lines_carry_the_request_id(capsys):
    client = make_client()
    configure_logging(Settings(log_format="json", _env_file=None))

    client.get("/api/_test/log", headers={"X-Request-ID": "abc-123"})

    lines = stderr_lines(capsys)
    assert lines
    for line in lines:
        record = json.loads(line)
        assert {"timestamp", "level", "logger", "message", "request_id"} <= record.keys()
    hello = [json.loads(line) for line in lines if json.loads(line)["message"] == "hello"]
    assert len(hello) == 1
    assert hello[0]["request_id"] == "abc-123"
    assert hello[0]["logger"] == "test"
    assert hello[0]["level"] == "INFO"


def test_json_includes_exc_info(capsys):
    configure_logging(Settings(log_format="json", _env_file=None))
    try:
        raise ValueError("boom")
    except ValueError:
        logging.getLogger("test").exception("failed")

    record = json.loads(stderr_lines(capsys)[-1])
    assert "ValueError: boom" in record["exc_info"]


def test_text_format_has_request_id(capsys):
    client = make_client()
    configure_logging(Settings(log_format="text", _env_file=None))

    client.get("/api/_test/log", headers={"X-Request-ID": "abc-123"})

    lines = [line for line in stderr_lines(capsys) if "hello" in line]
    assert len(lines) == 1
    assert "[abc-123]" in lines[0]


def test_outside_a_request_the_id_is_dash(capsys):
    configure_logging(Settings(log_format="text", _env_file=None))

    logging.getLogger("test").info("outside")

    lines = [line for line in stderr_lines(capsys) if "outside" in line]
    assert len(lines) == 1
    assert "[-]" in lines[0]


def test_configure_logging_is_idempotent():
    settings = Settings(_env_file=None)
    configure_logging(settings)
    configure_logging(settings)
    assert len(logging.getLogger().handlers) == 1
