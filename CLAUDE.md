# low-and-slow-cooking-lab-be

Backend of the Low & Slow Cooking Lab. Python 3.13 + FastAPI, managed with uv; tested with pytest, linted and formatted with ruff.

Architecture decisions live in the orchestrator repo, `docs/adr/`: ADR-0001 "Python + FastAPI for the backend" and ADR-0003 "Backend serves everything under /api; frontend calls it same-origin".

## Layout

- `src/low_and_slow_be/main.py`: `create_app()` and the module-level `app`.
- `src/low_and_slow_be/api.py`: `api_router` (prefix `/api`). All routes go under it; nothing is served outside `/api` (docs and OpenAPI included). No CORS.
- `src/low_and_slow_be/health.py`: `GET /api/health` liveness endpoint and its `HealthResponse` model.
- `tests/`: pytest tests.

## Commands

```bash
uv sync                                                        # install dependencies
uv run uvicorn low_and_slow_be.main:app --reload --port 8000   # dev server
uv run pytest                                                  # tests
uv run ruff check                                              # lint
uv run ruff format                                             # format (--check to verify only)
```

## Rules

- Never return `502`, `503` or `504` from the be: those statuses are reserved for the proxy in front of it (FE↔BE contract).
- Everything written to the repo (code, comments, commits) is in English.
