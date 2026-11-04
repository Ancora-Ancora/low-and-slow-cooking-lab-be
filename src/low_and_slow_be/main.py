from fastapi import FastAPI

from low_and_slow_be.api import api_router


def create_app() -> FastAPI:
    app = FastAPI(
        title="Low & Slow Cooking Lab API",
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        redoc_url=None,
        swagger_ui_oauth2_redirect_url="/api/docs/oauth2-redirect",
    )
    app.include_router(api_router)
    return app


app = create_app()
