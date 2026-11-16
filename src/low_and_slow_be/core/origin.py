from starlette.types import ASGIApp, Receive, Scope, Send

from low_and_slow_be.api import API_PREFIX
from low_and_slow_be.core.errors import problem_response

_UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


class OriginCheckMiddleware:
    """Refuse state-changing /api requests whose Origin header is not our own origin.

    A request without an Origin header passes (non-browser clients); browsers always send it
    on cross-site unsafe requests.
    """

    def __init__(self, app: ASGIApp, public_origin: str) -> None:
        self.app = app
        self.public_origin = public_origin.encode("latin-1")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and self._is_foreign(scope):
            response = problem_response(403, detail="Cross-origin request refused")
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)

    def _is_foreign(self, scope: Scope) -> bool:
        if scope["method"] not in _UNSAFE_METHODS:
            return False
        path = scope["path"]
        if path != API_PREFIX and not path.startswith(f"{API_PREFIX}/"):
            return False
        origin = dict(scope["headers"]).get(b"origin")
        return origin is not None and origin != self.public_origin
