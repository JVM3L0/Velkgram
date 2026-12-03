# Velkgram

Personal app: real-time wishlist alerts from Telegram deal channels (Python, Telethon, FastAPI; SQLite today, moving to Postgres).

- **Spec (source of truth):** `docs/superpowers/specs/2026-11-04-velkgram-design.md`
- **Plans / backlog:** `docs/superpowers/plans/`

## Stack direction (decided 2026-12-03)
The code today is **SQLite + plain SQL + per-module `.sql` migrations + server-rendered Jinja pages**. It is moving, in this order, to:
1. **Postgres** with **SQLAlchemy Core** (no ORM) and **Alembic** (one linear history), psycopg 3, **sync** engine. Tests run against real Postgres; SQLite leaves. Cutover is a short stop-the-world, not dual-running. Backups: a `pg_dump` job (Railway Hobby has no native ones).
2. **Async** (asyncpg), bottom-up and one module at a time, only after step 1 is stable.
3. A versioned **`/api/v1`** (OpenAPI) and a separate **React + Vite + TypeScript front** in `web/`, served from the same origin as the API; Jinja pages stay until each is replaced.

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
