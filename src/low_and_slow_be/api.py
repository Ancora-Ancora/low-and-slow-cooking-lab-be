from fastapi import APIRouter, Depends

from low_and_slow_be.accounts.router import auth_router, me_router
from low_and_slow_be.catalog.router import catalog_router
from low_and_slow_be.cooks.router import cooks_router
from low_and_slow_be.core.auth import require_user
from low_and_slow_be.core.errors import _PROBLEM_CONTENT, ERROR_RESPONSES, ProblemDetails
from low_and_slow_be.health.router import router as health_router

API_PREFIX = "/api"

# Every /api path that needs no session. tests/test_protected_routes.py fails on any other
# route that does not depend on `require_user`.
PUBLIC_PATHS = frozenset(
    {
        "/api/health",
        "/api/auth/login",
        "/api/auth/callback",
        "/api/auth/logout",
        "/api/docs",
        "/api/docs/oauth2-redirect",
        "/api/openapi.json",
    }
)

public_router = APIRouter()
public_router.include_router(health_router)
public_router.include_router(auth_router)

protected_router = APIRouter(
    dependencies=[Depends(require_user)],
    responses={
        401: {
            "model": ProblemDetails,
            "description": "Sign-in required",
            "content": _PROBLEM_CONTENT,
        }
    },
)
protected_router.include_router(me_router)
protected_router.include_router(catalog_router)
protected_router.include_router(cooks_router)

api_router = APIRouter(prefix=API_PREFIX, responses=ERROR_RESPONSES)
api_router.include_router(public_router)
api_router.include_router(protected_router)
