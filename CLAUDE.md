# Velkgram

Personal app: real-time wishlist alerts from Telegram deal channels (Python, Telethon, FastAPI; SQLite today, moving to Postgres).

- **Spec (source of truth):** `docs/superpowers/specs/2026-11-04-velkgram-design.md`
- **Plans / backlog:** `docs/superpowers/plans/`

## Stack direction (decided 2026-12-03)
The code today is **SQLite + plain SQL + per-module `.sql` migrations**, with a JSON API and a React front (the server-rendered Jinja pages were removed on 2026-12-04). It is moving, in this order, to:
1. **Postgres** with **SQLAlchemy Core** (no ORM) and **Alembic** (one linear history), psycopg 3, **sync** engine. Tests run against real Postgres; SQLite leaves. Cutover is a short stop-the-world, not dual-running. Backups: a `pg_dump` job (Railway Hobby has no native ones).
2. **Async** (asyncpg), bottom-up and one module at a time, only after step 1 is stable.
3. A versioned **`/api/v1`** (OpenAPI) and a separate **React + Vite + TypeScript front** in `web/`, served from the same origin as the API (done: every screen is React, Jinja is gone).

**Front layout (decided 2026-12-04):** `web/` stays in this repo (no separate repository) but is isolated from the backend: its own toolchain (`package.json`, lockfile, lint, tests), no Python imports it and it imports nothing from `velkgram/`; the only contract between them is the `/api/v1` OpenAPI schema (front types are generated from it). The Docker build gets a Node stage that outputs static files the backend serves; CI runs front and backend jobs independently, path-filtered. The empty `JVM3L0/Velkgram-Entrypoints` repo is unused.

**API v1 (2026-12-04):** the JSON API under `/api/v1` is implemented (session cookie + `X-Requested-With: velkgram` CSRF header; `<module>/api/` layers; contract in `web/openapi.json`, regenerate with `uv run python -m velkgram.apps.openapi_dump`; Swagger UI only with `WEB_API_DOCS=1`). Spec and plan: `docs/superpowers/specs/2026-12-04-velkgram-api-v1-design.md`, `docs/superpowers/plans/2026-12-04-velkgram-api-v1.md`. 

**React front (2026-12-04):** `web/` holds the whole interface: React + Vite + TypeScript (pnpm, TanStack Query, React Router, Motion for React with the Material 3 spring tokens), styled with Beer CSS (stylesheet only) and the app's own `velkgram.css` in `web/src/styles/base/`, the Velk brand and Google Sans Flex self-hosted. Every screen of the old Jinja app is rebuilt (login, feed, coupons, product, wishes, alerts, profile with Web Push, channels, status, users) and the Jinja pages, their routers, templates and static files are deleted. The backend serves `web/dist` at the site root (`apps/web/spa.py`, `WEB_DIST_DIR`) after `/api/v1`, `/img` and `/healthz`; the service worker `sw.js` ships with the front. The Docker image has a Node stage; CI has a path-filtered `web` job; the Playwright suite runs locally with `pnpm e2e` against `tests/e2e_front/server.py` (also the way to look at the app with fictional data, see the README). Spec and plans: `docs/superpowers/specs/2026-12-04-velkgram-react-front-design.md`, `docs/superpowers/plans/2026-12-04-velkgram-react-front.md`, `docs/superpowers/plans/2026-12-04-react-all-screens.md`.

**Status (2026-12-03):** step 1 is implemented behind `DATABASE_URL` (Postgres adapters, Alembic, `velkgram migrate-data`, `velkgram backup`, `apps/storage.py` picks the backend); SQLite is still the default and its adapters stay until the production cutover is confirmed (plan Task 12). Plan: `docs/superpowers/plans/2026-12-03-velkgram-postgres-migration.md`. Postgres tests need `DATABASE_URL_TEST` (see README).

Until a plan task says otherwise, existing code keeps following the SQLite rules in the skills; new migration work follows the target. Spec and plans: `docs/superpowers/`. If the code and these notes disagree, say so; don't pick silently.

## Project skills (load before working)
- `velkgram-architecture`: where code goes, module boundaries
- `velkgram-conventions`: naming, types, errors, logging, secrets, commits
- `velkgram-testing`: TDD, test layers, fakes, required checks
- `velkgram-task`: how a subagent executes one backlog task and reports

## Rules
- All repo artifacts in English; user-facing text (alerts, web UI) in Portuguese.
- Subagents run on Sonnet or Haiku only. `.claude/hooks/limit_subagent_model.py` enforces it and denies forks.
- Never commit secrets, `.env`, `*.session`, or database files. Never push without being asked.

## Checks
```bash
uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run lint-imports && uv run pytest -q
```
