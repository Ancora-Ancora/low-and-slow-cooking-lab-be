from fastapi import FastAPI

from low_and_slow_be.api import API_PREFIX, api_router
from low_and_slow_be.core.config import get_settings
from low_and_slow_be.core.errors import register_error_handlers
from low_and_slow_be.core.logging import RequestIdMiddleware, configure_logging


def create_app() -> FastAPI:
    configure_logging(get_settings())
    app = FastAPI(
        title="Low & Slow Cooking Lab API",
        docs_url=f"{API_PREFIX}/docs",
        openapi_url=f"{API_PREFIX}/openapi.json",
        redoc_url=None,
        swagger_ui_oauth2_redirect_url=f"{API_PREFIX}/docs/oauth2-redirect",
    )
    register_error_handlers(app)
    app.add_middleware(RequestIdMiddleware)
    app.include_router(api_router)
    return app


app = create_app()
