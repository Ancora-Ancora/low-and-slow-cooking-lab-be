from collections.abc import Mapping
from http import HTTPStatus
from typing import Any, Literal

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

PROBLEM_JSON = "application/problem+json"


class ValidationErrorItem(BaseModel):
    loc: list[str | int]
    msg: str
    type: str


class ExistingRef(BaseModel):
    """The animal or cut a `409` duplicate collides with."""

    kind: Literal["animal", "cut"]
    id: str


class ProblemDetails(BaseModel):
    type: str = "about:blank"
    title: str
    status: int
    detail: str | None = None
    errors: list[ValidationErrorItem] | None = None
    existing: ExistingRef | None = None
    cooks_in_use: int | None = None
    same_cook_id: str | None = None
    same_cook_number: int | None = None


class DomainError(Exception):
    status_code: int

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class Unauthorized(DomainError):
    status_code = 401


class Forbidden(DomainError):
    status_code = 403


class NotFound(DomainError):
    status_code = 404


class Conflict(DomainError):
    status_code = 409

    def __init__(
        self,
        detail: str,
        existing: ExistingRef | None = None,
        cooks_in_use: int | None = None,
        same_cook_id: str | None = None,
        same_cook_number: int | None = None,
    ) -> None:
        super().__init__(detail)
        self.existing = existing
        self.cooks_in_use = cooks_in_use
        self.same_cook_id = same_cook_id
        self.same_cook_number = same_cook_number


class Unprocessable(DomainError):
    """A well-formed request whose value the service refuses; `field` is named in `errors`."""

    status_code = 422

    def __init__(self, detail: str, field: str, *more_fields: str) -> None:
        super().__init__(detail)
        self.field = field
        self.fields = (field, *more_fields)


def problem_response(
    status: int,
    detail: str | None = None,
    errors: list[ValidationErrorItem] | None = None,
    headers: Mapping[str, str] | None = None,
    existing: ExistingRef | None = None,
    cooks_in_use: int | None = None,
    same_cook_id: str | None = None,
    same_cook_number: int | None = None,
) -> JSONResponse:
    # Contract: the be never answers 5xx other than 500 (the proxy owns 502/503/504), and a
    # 500 reveals no internals. Unknown statuses are not representable, so they become 500.
    if status >= 500 or status not in HTTPStatus._value2member_map_:
        status = 500
    if status == 500:
        detail = None
    problem = ProblemDetails(
        title=HTTPStatus(status).phrase,
        status=status,
        detail=detail,
        errors=errors if status == 422 else None,
        existing=existing if status == 409 else None,
        cooks_in_use=cooks_in_use if status == 409 else None,
        same_cook_id=same_cook_id if status == 409 else None,
        same_cook_number=same_cook_number if status == 409 else None,
    )
    return JSONResponse(
        problem.model_dump(mode="json", exclude_none=True),
        status_code=status,
        headers=dict(headers) if headers else None,
        media_type=PROBLEM_JSON,
    )


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    async def handle_domain_error(request: Request, exc: DomainError):
        if isinstance(exc, Unprocessable):
            items = [
                ValidationErrorItem(loc=["body", f], msg=exc.detail, type="value_error")
                for f in exc.fields
            ]
            return problem_response(exc.status_code, detail=exc.detail, errors=items)
        if isinstance(exc, Conflict):
            return problem_response(
                exc.status_code,
                detail=exc.detail,
                existing=exc.existing,
                cooks_in_use=exc.cooks_in_use,
                same_cook_id=exc.same_cook_id,
                same_cook_number=exc.same_cook_number,
            )
        return problem_response(exc.status_code, detail=exc.detail)

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(request: Request, exc: StarletteHTTPException):
        detail = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
        return problem_response(exc.status_code, detail=detail, headers=exc.headers)

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError):
        errors = [
            ValidationErrorItem(loc=list(e["loc"]), msg=e["msg"], type=e["type"])
            for e in exc.errors()
        ]
        return problem_response(422, errors=errors)

    _problem_json_only_in_openapi(app)


def _problem_json_only_in_openapi(app: FastAPI) -> None:
    """Drop the `application/json` entry FastAPI adds next to `model=` errors."""
    generate = app.openapi

    def openapi() -> dict:
        if app.openapi_schema is None:
            schema = generate()
            for path_item in schema.get("paths", {}).values():
                for operation in path_item.values():
                    for code, response in operation.get("responses", {}).items():
                        if code != "default" and not code.startswith("4"):
                            continue
                        content = response.get("content")
                        if content and PROBLEM_JSON in content:
                            content.pop("application/json", None)
        return app.openapi_schema

    app.openapi = openapi


PROBLEM_CONTENT = {PROBLEM_JSON: {"schema": {"$ref": "#/components/schemas/ProblemDetails"}}}


def openapi_problem(description: str) -> dict[str, Any]:
    """One `responses=` entry documenting an error as `application/problem+json`."""
    return {"model": ProblemDetails, "description": description, "content": PROBLEM_CONTENT}


ERROR_RESPONSES: dict[int | str, dict] = {
    422: openapi_problem("Validation error"),
    "default": openapi_problem("Error"),
}
