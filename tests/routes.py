from collections.abc import Iterable

from fastapi import FastAPI
from starlette.routing import BaseRoute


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
