from collections.abc import Iterable

from fastapi import FastAPI
from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute
from starlette.routing import BaseRoute

from low_and_slow_be.core.auth import require_user


def _walk(routes: Iterable[BaseRoute], prefix: str) -> list[str]:
    paths: list[str] = []
    for route in routes:
        router = getattr(route, "original_router", None)
        if router is not None:
            # FastAPI wraps an included router without a `path`. Its routes'
            # paths already hold the router's own prefix, and the include
            # prefix already holds the enclosing router's prefix.
            include_prefix = route.include_context.prefix  # type: ignore[attr-defined]
            paths += _walk(router.routes, prefix + include_prefix)
        elif (path := getattr(route, "path", None)) is not None:
            paths.append(prefix + path)
    return paths


def all_route_paths(app: FastAPI) -> list[str]:
    """Every route path of `app`, including routes hidden from the OpenAPI schema."""
    return _walk(app.routes, "")


def _calls(dependant: Dependant) -> set:
    calls = {dependant.call}
    for sub in dependant.dependencies:
        calls |= _calls(sub)
    return calls


def _walk_unprotected(
    routes: Iterable[BaseRoute], prefix: str, include_deps: frozenset
) -> list[str]:
    paths: list[str] = []
    for route in routes:
        router = getattr(route, "original_router", None)
        if router is not None:
            context = route.include_context  # type: ignore[attr-defined]
            deps = include_deps | {d.dependency for d in context.dependencies}
            paths += _walk_unprotected(router.routes, prefix + context.prefix, deps)
        elif (path := getattr(route, "path", None)) is not None:
            guarded = require_user in include_deps
            if isinstance(route, APIRoute):
                guarded = guarded or require_user in _calls(route.dependant)
            if not guarded:
                paths.append(prefix + path)
    return paths


def unprotected_routes(app: FastAPI, allowlist: Iterable[str]) -> list[str]:
    """Paths under /api, outside `allowlist`, whose dependencies do not include `require_user`.

    Includes routes hidden from the OpenAPI schema inside included routers.
    """
    allowed = set(allowlist)
    return [
        path
        for path in _walk_unprotected(app.routes, "", frozenset())
        if path.startswith("/api") and path not in allowed
    ]
