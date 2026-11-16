import json

from fastapi import APIRouter

from low_and_slow_be.export_openapi import SNAPSHOT_PATH
from low_and_slow_be.main import create_app


def committed_snapshot() -> dict:
    return json.loads(SNAPSHOT_PATH.read_text())


def test_snapshot_matches_the_app():
    assert committed_snapshot() == create_app().openapi(), (
        "openapi.json is stale: run uv run python -m low_and_slow_be.export_openapi"
    )


def test_snapshot_documents_problem_details_for_health():
    snapshot = committed_snapshot()
    health_default = snapshot["paths"]["/api/health"]["get"]["responses"]["default"]
    schema = health_default["content"]["application/problem+json"]["schema"]
    assert schema == {"$ref": "#/components/schemas/ProblemDetails"}
    schemas = snapshot["components"]["schemas"]
    assert "ProblemDetails" in schemas
    assert "ValidationErrorItem" in schemas


def test_snapshot_detects_a_changed_endpoint():
    app = create_app()
    probe = APIRouter()

    @probe.get("/api/_test_only")
    def _probe() -> dict[str, str]:
        return {"probe": "yes"}

    app.include_router(probe)
    assert app.openapi() != committed_snapshot()


def test_snapshot_401_of_me_is_problem_json_only():
    responses = committed_snapshot()["paths"]["/api/me"]["get"]["responses"]
    assert list(responses["401"]["content"]) == ["application/problem+json"]
