from routes import unprotected_routes

from low_and_slow_be.api import PUBLIC_PATHS
from low_and_slow_be.main import create_app


def test_every_api_route_is_public_or_protected():
    assert unprotected_routes(create_app(), PUBLIC_PATHS) == []


def test_checker_reports_an_unprotected_route():
    app = create_app()

    @app.get("/api/_open")
    def open_route() -> dict:
        return {}

    assert unprotected_routes(app, PUBLIC_PATHS) == ["/api/_open"]
