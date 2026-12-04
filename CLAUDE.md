# low-and-slow-cooking-lab-be

Backend of the Low & Slow Cooking Lab. Python 3.13 + FastAPI, managed with uv; tested with pytest, linted and formatted with ruff.

Architecture decisions live in the orchestrator repo, `docs/adr/`: ADR-0001 "Python + FastAPI for the backend", ADR-0003 "Backend serves everything under /api; frontend calls it same-origin", ADR-0004 (database session handling) and ADR-0005.

## Layout

- `src/low_and_slow_be/main.py`: `create_app()` and the module-level `app`.
- `src/low_and_slow_be/api.py`: `API_PREFIX` (`/api`), `public_router`, `protected_router`, `PUBLIC_PATHS` and `api_router` (which includes both). All routes go under it; nothing is served outside `/api` (docs and OpenAPI included). No CORS. Trailing slashes keep FastAPI's default `redirect_slashes`: `GET /api/health/` answers `307` to `/api/health` (the `Location` is absolute, built from the `Host` header); fe always calls the canonical path.
  - **Protected-route convention:** a new feature router goes into `protected_router` (it requires a session, 401 otherwise), never straight onto `api_router`. `PUBLIC_PATHS` grows only for endpoints the spec makes public. An endpoint that needs the user takes `user: CurrentUser`. `tests/test_protected_routes.py` enforces this: when it goes red for a new route, move the router to `protected_router`; do not add the path to `PUBLIC_PATHS`.
- `src/low_and_slow_be/<feature>/`: one package per feature. `router.py` (HTTP only: path, status, dependencies), `schemas.py` (Pydantic models), `service.py` (application logic, raises domain exceptions), `models.py` (SQLAlchemy ORM models), `repository.py` (optional, only when queries get non-trivial).
- `src/low_and_slow_be/health/`: `GET /api/health` liveness endpoint (`router.py`) and its `HealthResponse` model (`schemas.py`).
- `src/low_and_slow_be/accounts/`: users, sessions and sign-in. `router.py` has `auth_router` (`GET /api/auth/login`, `GET /api/auth/callback`, `POST /api/auth/logout`: ends the session and returns the provider's end-session address as `redirect_to`) and `me_router`; `oidc.py` (`OidcClient`) talks to the provider (discovery, PKCE, code redemption, ID-token validation with joserfc); sign-in attempts are `sign_in_attempts` rows named by the `lsl_signin` cookie, single use, valid 10 minutes. Provider tokens never leave `OidcClient.redeem`.
- `src/low_and_slow_be/catalog/`: the meat catalog. `models.py` has `ButcheryStyle`, `Animal`, `ButcherChart`, `Cut`, `CutSynonym`, `CutPart` (composite cuts), `NameKey` (one row per name and synonym, for duplicate checks and search; GIN `pg_trgm` index on `search_key`) and `CustomCutCounter`. Ids are strings (catalog keys such as `beef-italian-12`, UUID text for additions); `owner_id IS NULL` marks catalog rows. `keys.py`: `name_key` (case, spacing; keeps accents) and `search_key` (also drops accents). `router.py` has `catalog_router` (`/api/catalog`: `GET /animals`, `GET /charts/{id}`, `GET /cuts/{id}`, `GET /search`, `POST /animals`, `POST /charts/{id}/cuts`, `PATCH`/`DELETE /animals/{id}` and `/cuts/{id}`; an id that is not a known visible row, malformed or not, answers 404 (the repository skips the query for ids over 64 characters or with control characters); names and `q` reject control characters), `service.py` the logic (additions write their `name_keys` rows in the same transaction and raise `Conflict(..., existing=ExistingRef(...))` on a duplicate), `repository.py` the queries, `visible(model, user_id)` (catalog rows plus the user's own), the duplicate lookups and `next_cut_number` (the `custom_cut_counters` upsert), `schemas.py` the contract shapes. `export.py` renders the catalog tables to `catalog.json` (`render`, `CATALOG_PATH`; run as `python -m low_and_slow_be.catalog.export`). Other users' additions answer 404.
- `src/low_and_slow_be/cooks/`: the user's cooks. `models.py` has `Cook` (table `cooks`; `number` per user and cut, unique `uq_cooks_number`, taken from `CookNumber` (table `cook_numbers`, the last number handed out per user and cut); identity unique `uq_cooks_identity`, `UNIQUE NULLS NOT DISTINCT` so a missing parameter counts as a value), `CookingSession` and `CookNumber`; `identity.py` is the one place that finds a cook by identity (`_find_cook`), numbers a cook within its cut (`next_number`), records a session (`record_cooking`), changes or merges an identity (`reidentify`: when another cook of the user has the identity it raises `SameIdentity`, a `409` with `same_cook_id` and `same_cook_number`, unless `merge` is set, which runs SQL `merge_cooks(target, source)` and returns the target) and consolidates (`consolidate`, SQL `consolidate_cooks(owner)`, one user or all). Migration `c5e1a9d3f207` creates these tables, indexes and functions, and merges the cooks that already share an identity; check constraints mirror the spec ranges; `cut_id` is a foreign key with `NO ACTION`, not `RESTRICT`, so deleting a user cascades to both their custom cuts and cooks). `users.units` (`metric` or `us`) lives on `accounts.models.User`. `router.py` has `cooks_router` (`/api/cooks`: `GET ""` (the list: `order`, `q`, `animal`, `method`, `cut`), `POST /cookings` (records a cooking: the session goes to the cook with the same identity, else to a new cook; `201` with `cook`, `session`, `new_cook`), `GET /facets`, `PUT /order`, `GET /{cook_id}`, `PATCH /{cook_id}` (an identity another cook has answers `409` unless the body sets `merge`, which merges into that cook), `DELETE /{cook_id}` (its sessions go with it), `PATCH /{cook_id}/sessions/{session_id}` (`null` clears weight, rating or notes; a notes change recomputes `notes_search`) and `DELETE /{cook_id}/sessions/{session_id}` (answers `{cook_deleted}`: the cook's last session takes the cook with it, after `lock_user`, as `record_cooking`); an id that is not the user's cook, malformed or not, answers 404; `tests/test_claude_md.py` fails when a route is missing here), `schemas.py` the contract shapes (`CookUpdate` applies only the fields sent, `model_fields_set`), `service.py` the logic (every save recomputes `method_key`, the method's spelling taken from the user's other cooks, and the three `*_search` columns; a cut the user cannot see raises `Unprocessable(..., "cut_id")`, answered `422` with `errors` naming the field), `repository.py` the queries (`lock_user` before taking positions; writes read the cook with `visible_cook(..., for_update=True)`, after `lock_user` when they take it, so the lock order is always user, then cook).
- `src/low_and_slow_be/core/`: shared plumbing (config, db, errors, logging, models `Base`). `auth.py`: the `lsl_session` cookie helpers and the `CurrentUser` dependency (`require_user`, 401 without a valid session); `clock.py`: `get_clock`, overridable in tests; `origin.py`: `OriginCheckMiddleware`, which answers 403 to unsafe `/api` requests from another `Origin`; `params.py`: `SearchQuery`, the shared `q` query parameter, and `has_control_char`; `errors.py` `openapi_problem(description)` builds a `responses=` entry (never hand-build `{"model": ProblemDetails, ...}`). Features never import another feature's `router`, nor a `_private` name from `core`; `core` imports no feature (except `auth.py` -> `accounts`, `origin.py` -> `api`).
- `src/low_and_slow_be/models.py`: model registry for Alembic. A new feature's `models` module must be imported here, or autogenerate and the drift test will not see its tables.
- `migrations/`: Alembic environment and `versions/`; `alembic.ini` at the be root.
- Dependency rules: `router` → `service` → `models` (and `repository` when present). Nothing depends upward; services never import FastAPI.
- `tests/`: pytest tests.

## Configuration

Copy `.env.example` to `.env` (git-ignored) and adjust. `DATABASE_URL` and `TEST_DATABASE_URL` must differ. `LOG_LEVEL` sets the root logging level: `DEBUG`, `INFO` (default), `WARNING`, `ERROR` or `CRITICAL`, in any case; `LOG_FORMAT` is `text` (humans) or `json` (log collectors).
`OIDC_ISSUER`, `OIDC_CLIENT_ID` and `OIDC_CLIENT_SECRET` configure the sign-in provider; `PUBLIC_ORIGIN` is the browser-facing origin (the redirect URI is `PUBLIC_ORIGIN/api/auth/callback`, and `OriginCheckMiddleware` refuses unsafe `/api` requests from any other `Origin`); `SESSION_COOKIE_SECURE` (default `true`) sets the `Secure` flag on session cookies.

### Sign-in for local development

The defaults point at a mock OIDC provider on port 9400: run `uv run oidc-provider-mock --port 9400` next to the dev server. Its authorization page asks for a subject; any value signs you in.

- Safari did not accept `Secure` cookies over `http://localhost`: when testing on Safari, set `SESSION_COOKIE_SECURE=false` in your local `.env` only.
- A phone on the LAN (`http://192.168.x.x`) loses `Secure` cookies (and the service worker): use a tunnel with HTTPS instead.

## Patterns

- Services raise the domain errors `Unauthorized` / `Forbidden` / `NotFound` / `Conflict` from `core/errors.py`; they never raise `HTTPException`, and never one with a 5xx status. `problem_response` forces any 5xx to a bare 500 anyway.
- Endpoints that touch the database are plain `def` (not `async def`) and take the session as `session: SessionDep` (from `core/db.py`, ADR-0004). `SessionDep` commits before the response is sent, so a failed commit becomes a 500; do not use a bare `Depends(get_session)`.
- DB tests request the `db_session` or `client` fixtures (`tests/conftest.py`) and need PostgreSQL up. Tests that do not need the database must not request them; HTTP tests without the database use the `app_client` fixture (a `TestClient` on a fresh `create_app()`), not a module-level client.
- Sign-in tests use a real provider: the session fixture `oidc_provider` (`tests/oidc_provider.py`) runs `oidc-provider-mock` in a thread and yields its issuer; `auth_client` is a DB `TestClient` on `https://testserver` (so `Secure` cookies are sent) pointed at it; `sign_in(client, issuer, sub=..., deny=..., **login_params)` drives the whole flow and returns the callback response.
- `tests/routes.py` `all_route_paths(app)` lists every route path, including ones hidden from OpenAPI inside included routers.

## Commands

```bash
uv sync                                                        # install dependencies
uv sync --locked                                               # install exactly from uv.lock, failing when it is out of date (CI does this)
uv run uvicorn low_and_slow_be.main:app --reload --port 8000   # dev server
docker compose up -d                                           # PostgreSQL (run in the orchestrator repo)
uv run alembic upgrade head                                    # apply migrations to the dev database
uv run alembic revision --autogenerate -m "..."                # new migration (review it, then commit)
uv run python -m low_and_slow_be.export_openapi                # re-export openapi.json (after any API change)
uv run python -m low_and_slow_be.catalog.export                # re-export catalog.json (reads DATABASE_URL; run against a database migrated to head)
uv run oidc-provider-mock --port 9400                          # mock sign-in provider for local development
uv run pytest                                                  # tests (DB tests need PostgreSQL up)
uv run ruff check                                              # lint
uv run ruff format                                             # format
uv run ruff format --check                                     # verify the format only (CI does this)
```

## CI

`.github/workflows/ci.yml` (workflow `CI`) runs on pull requests to `develop`, on pushes to `develop` and manually. A newer push cancels the superseded run of the same pull request; runs on `develop` and manual runs are never cancelled while running: they have one group per commit (`github.sha`), so a run waits for an earlier one on the same commit, and of several runs waiting on one commit only the newest is kept. Branches without a pull request are not tested.

- One job, `checks` (15-minute limit), with a `postgres:18.1` service. It runs the same commands as `## Commands`: `uv sync --locked`, `uv run ruff check`, `uv run ruff format --check`, `uv run pytest`.
- `tests/test_ci_workflow.py` pins the workflow's shape: update both together.
- Merge gate: merge a pull request only when `gh pr checks <n>` is green on its latest commit; wait with `gh pr checks <n> --watch`. GitHub does not enforce this (private repos on the Free plan have no required checks).
- A change spanning be and fe: merge the be pull request first, then rerun the fe pull request's checks against the merged be (`gh run rerun <run-id>`) and wait for green before merging it.

## Rules

- Never return `502`, `503` or `504` from the be: those statuses are reserved for the proxy in front of it (FE↔BE contract).
- Any API change re-exports `openapi.json` (`uv run python -m low_and_slow_be.export_openapi`) in the same commit; `tests/test_openapi_snapshot.py` fails until you do.
- A catalog data migration re-exports `catalog.json` (`uv run python -m low_and_slow_be.catalog.export`, against a database migrated to head) in the same commit; `tests/test_catalog_export.py` fails until you do.
- Everything written to the repo (code, comments, commits) is in English.
