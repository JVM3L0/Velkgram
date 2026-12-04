# API v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Serve a versioned JSON API under `/api/v1` (OpenAPI, session cookie, CSRF header) that exposes what the Jinja pages show, as the contract for the React front in `web/`.

**Architecture:** A new `api/` layer per module (`router.py`, `schemas.py`) beside `web/`, mounted by `apps/web/main.py` under `/api/v1`. Same services, ports and queries as the pages; Pydantic schemas are the contract, committed as `web/openapi.json` with a drift test.

**Tech Stack:** Python 3.13, FastAPI, Pydantic v2, pytest, existing Postgres test fixtures.

**Status:** Tasks 1-10 done (2026-12-04), code review fixed (8 findings: empty `since`, odd-digit ids, alerts keyset cursor, `PUT /wishes` keeping `enabled`, `newest_cursor` on the first page only, cursor timestamp range, a body cap that also counts chunked bodies, term and `q` length limits). Nothing is pushed. Deviations: `POST /users/{id}/password-reset` (the server generates the password), alerts use an opaque cursor over the history port's offset, `GET /coupons/filters` added, the page's product-series logic moved to `offers/services/product_page.py`, `ApiError` lives in `shared/api_errors.py`, and the CSRF coverage test walks `app.openapi()` (this FastAPI nests routes lazily).

**Spec:** `docs/superpowers/specs/2026-12-04-velkgram-api-v1-design.md`. Its decisions are binding (ids as strings, phase order, docs off in production); if a task contradicts it, stop and report.

## Global Constraints
- The Jinja pages, their routes and templates are not changed or removed by any task here.
- `api/` follows the `web/` rules: own services, ports and public APIs only; never `*/adapters`, never another module's internals. Only `apps/*` wires adapters.
- Pydantic only in `api/` (and `apps/`); `*/domain` and `*/services` stay free of it.
- User-facing `message` in pt-BR; paths, fields and codes in English.
- Telegram `channel_id` and `message_id` are strings in every response.
- No new business logic in `api/`: reuse the page layer's parsing, moving it to a shared helper when both need it, with the page tests still green.
- TDD, red first. Full checks before each commit: `uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run lint-imports && uv run pytest -q`.
- Never commit secrets or `.env`. Never push.
- Load `velkgram-architecture`, `velkgram-conventions`, `velkgram-testing`, `velkgram-task`. Subagents run on Sonnet or Haiku; implementers never dispatch subagents.

## Review Focus
1. **Auth and CSRF.** Every route but login needs a session; every non-GET needs the header; one parametrised test walks the generated route table. Tasks 1 and 2.
2. **User scoping.** User A never reads or changes user B's wishes, alerts or push subscriptions. Tasks 5 to 8.
3. **Contract stability.** Schemas independent of domain dataclasses; `web/openapi.json` drift test. Task 3.
4. **Id precision.** No Telegram id leaves the API as a JSON number. Tasks 4 and 5.
5. **Parity with the pages.** Same filters, same ordering, same statement counts on the feed. Tasks 4 and 5.
6. **Boundaries.** import-linter contracts include every `api` package. Task 1.

## Phase 1: foundation

### Task 1: the `api/` layer and its boundaries
**Files:** `velkgram/<module>/api/__init__.py` for accounts, channels, wishlist, ingestion, alerting, offers; `pyproject.toml` (import-linter); `velkgram/apps/web/api.py` (the `/api/v1` router, mounted from `main.py`).
- [ ] Add the packages and add `velkgram.<module>.api` to every module boundary contract's forbidden list and to the "only apps import adapters" contract, next to the existing `web` entries.
- [ ] A test that `lint-imports` fails when an `api` module imports an adapter (temporary file, removed), then passes.
- [ ] `apps/web/api.py` builds an `APIRouter(prefix="/api/v1")` and `main.py` includes it; `GET /api/v1/health` is not added (the existing healthcheck stays).

### Task 2: error shape, CSRF guard, auth dependencies
**Files:** `velkgram/apps/web/api_support.py` (new), `tests/apps/test_api_foundation.py`.
- [ ] Exception handlers for `/api/v1` only: `{"error": {"code", "message", "fields"}}` for validation (422 becomes 400 `validation`), HTTP errors, and unhandled `InvalidWish`-style domain errors raised by routes.
- [ ] `require_api_user` and `require_api_admin`: like `require_user`/`require_admin` but `401 unauthenticated` and `403 forbidden` as JSON, never a redirect.
- [ ] CSRF dependency on the whole `/api/v1` router: non-GET without `X-Requested-With: velkgram`, or with a mismatching `Origin`, returns `403 csrf`.
- [ ] One parametrised test over `app.routes` asserting every `/api/v1` non-GET route rejects a call without the header, so a route added later cannot skip the guard.

### Task 3: auth endpoints, `/me`, OpenAPI file
**Files:** `velkgram/accounts/api/{router,schemas}.py`, `web/openapi.json`, `tests/accounts/api/`, `tests/apps/test_openapi_contract.py`.
- [ ] `POST /auth/login` (reuse `UserCommands.authenticate` and `LoginThrottle`; `401`, `429` with JSON errors), `POST /auth/logout`, `GET /me`.
- [ ] `/api/v1/docs` and `/redoc` mounted only when `WEB_API_DOCS=1` (Settings field, default off); `/api/v1/openapi.json` always served to logged-in users.
- [ ] A script `uv run python -m velkgram.apps.openapi_dump` writes `web/openapi.json`; the drift test fails with the command to run when the committed file differs.

## Phase 2: read endpoints

### Task 4: feed, filters and live counts
**Files:** `velkgram/offers/api/{router,schemas}.py`, shared filter parsing moved out of `offers/web/` if both need it, tests.
- [ ] `GET /offers` (`q`, `min`, `max`, `store[]`, `priced`, `channel`, `cursor`, `limit` capped at 100) returning cards with `peers[]`, ids as strings, opaque `next_cursor`.
- [ ] `GET /offers/filters` (stores seen with display names, channels) and `GET /offers/new?since=` (count only).
- [ ] Assert the statement count of the feed request equals the page's (peers stay batched), and a cursor round trip with a 64-bit id above 2^53.

### Task 5: product page, coupons
**Files:** same module, `tests/offers/api/`.
- [ ] `GET /offers/{channel_id}/{message_id}` (card plus same-product history across stores; 404 `not_found`), `GET /coupons`, `GET /coupons/new`.
- [ ] Card image stays `GET /img/...`; `image_url` in the schema points to it or the store image as today.

### Task 6: wish product history
**Files:** `velkgram/offers/api/`, tests.
- [ ] `GET /wishes/{id}/product` (stats, chart points, first matches page, `range_days`), `GET /wishes/{id}/matches`, `GET /wishes/{id}/history`, `POST /wishes/{id}/history/retry`.
- [ ] Scoping test: another user's wish id returns `404`, never its data.

## Phase 3: writes, admin, push

### Task 7: wishes CRUD and account writes
**Files:** `velkgram/wishlist/api/`, `velkgram/accounts/api/`, tests.
- [ ] `GET/POST /wishes`, `GET/PUT/DELETE /wishes/{id}`, `PUT /wishes/{id}/enabled`; `InvalidWish.message_pt` becomes the `fields`/`message` of a `400 invalid_wish`.
- [ ] `PUT /me/telegram`, `PUT /me/password`, `POST /me/telegram/test`, `PUT /me/theme`, reusing the page's rules and error texts.

### Task 8: admin (users, channels, ingestion) and alerts
**Files:** `velkgram/accounts/api/`, `velkgram/channels/api/`, `velkgram/ingestion/api/`, `velkgram/alerting/api/`, tests.
- [ ] `/users` routes, `/channels` routes, `GET /system/ingestion`, all admin only (`403 forbidden` for others); `GET /alerts` scoped to the user, cursor-paginated.

### Task 9: push
**Files:** `velkgram/alerting/api/push.py`, tests.
- [ ] `GET /push/key`, `POST /push/subscribe`, `/unsubscribe`, `/status`, `/test` with the page router's contracts and the subscription cap, JSON errors.

### Task 10: wrap-up
- [ ] Regenerate `web/openapi.json`; update `CLAUDE.md` (status), the `velkgram-architecture` skill (the `api/` layer in the layout and the "where does my code go" table), and the README (the `WEB_API_DOCS` variable).
- [ ] Run the code-review skill over the whole branch and fix findings. Push only when asked.
