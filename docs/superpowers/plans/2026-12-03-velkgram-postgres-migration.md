# Postgres Migration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Replace SQLite with Postgres (SQLAlchemy Core + Alembic) with identical behaviour, a verified data copy and a backup job.

**Architecture:** Each module gets `adapters/postgres/` (SQLAlchemy Core) implementing its existing ports; the contract suites are the acceptance test. Alembic owns one linear schema history. A one-shot `migrate-data` command copies SQLite into Postgres at cutover. Domain and services are untouched.

**Tech Stack:** Python 3.13, SQLAlchemy 2.x Core, psycopg 3 (sync), Alembic, Postgres 16+, pytest, GitHub Actions service container.

**Status:** Tasks 1-11 done (2026-12-03); Task 12 waits for the production cutover. Deviations: one Alembic revision per module group (0001-0008, search in 0008), `pg_transaction` instead of `transaction`, no `alembic.ini`, the backup destination defaulted to S3-compatible (see the spec), and the wish-name and alert-dedup concurrency tests were dropped because neither has a uniqueness rule today.

**Spec:** `docs/superpowers/specs/2026-12-03-velkgram-postgres-migration-design.md`. Its decisions and translation table are binding; if a task contradicts them, stop and report.

## Decisions
- Sync engine only. No asyncpg, no ORM, no SQLite dialect in new code.
- Table objects per module in `<module>/adapters/postgres/tables.py`. Never a cross-module join (rule 5).
- Hand-written Alembic revisions, one linear history, file names `NNNN_<module>_<what>.py`.
- Contract suites get a `postgres` param **before** any SQLite code is removed; the `sqlite` param is deleted only in Task 12.
- The backup destination and scheduler are open questions in the spec; Task 11 starts by asking the user.

## Global Constraints
- User-facing text stays pt-BR; everything else English.
- New dependencies only: `sqlalchemy`, `psycopg[binary]`, `alembic` (and the backup client chosen in Task 11). Add through `uv add`.
- `uv run lint-imports` keeps every contract; add `sqlalchemy`, `psycopg` and `alembic` to the forbidden lists of `*/domain` and `*/services`. Only `apps/*` imports `*/adapters`.
- Tests never use `.env`, the real `data/velkgram.db` or the production database. Postgres tests use the `DATABASE_URL_TEST` server, one isolated database per xdist worker.
- Alert first: no storage change may block alert delivery; keep the existing error handling around the stores.
- TDD: run each test red before implementing. Full checks before each commit: `uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run lint-imports && uv run pytest -q`.
- Never commit secrets, `.env`, `*.session` or database files. Never push.
- Load the skills `velkgram-architecture`, `velkgram-conventions`, `velkgram-testing` and `velkgram-task`.
- Subagents run on Sonnet or Haiku. Implementers never dispatch subagents.

## Review Focus
1. **Concurrency.** `BEGIN IMMEDIATE` serialized every writer; under MVCC each check-then-act block needs a constraint, `ON CONFLICT` or `FOR UPDATE`. Tasks 3 to 9.
2. **Search parity.** The golden-query test on realistic data: same hits for diacritics, prefixes of the last token, multi-token queries. Task 8.
3. **Data copy fidelity.** Counts and checksums per table, BIGINT ids, invalid `coupons` JSON to `NULL`, sequences reset, timestamps with correct timezone. Task 10.
4. **No leaks of `DATABASE_URL`.** Never in logs, `repr`, exceptions or CLI output. Tasks 1 and 10.
5. **Boundaries.** No `sqlalchemy` outside adapters, `shared/db.py` and `apps/`; no cross-module table access. Every task.
6. **Test isolation and speed.** xdist workers never share a database; the `slow` run stays under its current wall time plus 50 %. Task 2.

---

### Task 1: Dependencies, settings and engine
**Files:**
- Modify: `pyproject.toml`, `uv.lock` (via `uv add`), `velkgram/shared/config.py`, `.env.example`, `README.md` (env table), `velkgram/shared/db.py`.
- Tests: `tests/shared/test_config.py`, `tests/shared/test_db_postgres.py`.

**Interfaces (produces):**
- `Settings.database_url: str | None`, masked in `repr` like `web_secret_key`.
- `shared.db.make_engine(url, *, pool_size=...) -> Engine` and `transaction(engine) -> ContextManager[Connection]` (commit on success, rollback on error). The SQLite helpers stay until Task 12.

- [ ] Red tests: `load_settings` reads `DATABASE_URL`; `repr` masks it; a `postgresql://` URL is normalized to the psycopg driver (`postgresql+psycopg://`).
- [ ] Red test: `transaction` commits, rolls back on exception, and nested use is rejected.
- [ ] Implement, run the full checks, commit: `feat(db): add the SQLAlchemy engine and DATABASE_URL setting`.

### Task 2: Postgres test infrastructure and CI
**Files:**
- Modify: `tests/conftest.py` (or a new `tests/pg.py`), `.github/workflows/ci.yml`, `tests/contracts/*` fixtures as they are touched later.
- Docs: `README.md` (how to run Postgres tests locally, e.g. a `docker run` line).

**Interfaces (produces):**
- Fixture `pg_engine`: creates one database per xdist worker (from a template that already has the schema, or one schema per worker), truncates between tests, drops at session end. Skips with a clear message when `DATABASE_URL_TEST` is unset locally; CI always sets it.
- CI: a `postgres:16` service container with a health check, `DATABASE_URL_TEST` exported to both pytest steps.

- [ ] Red test: two workers get different databases; a table written in one test is empty in the next.
- [ ] Measure and note the `slow` run wall time before and after in the commit body.
- [ ] Implement, run the full checks, commit: `test(db): add per-worker Postgres fixtures and a CI service`.

### Task 3: Alembic skeleton, shared and accounts
**Files:**
- Create: `alembic.ini`, `velkgram/shared/alembic/env.py`, `velkgram/shared/alembic/versions/`, `velkgram/shared/adapters/postgres/tables.py` (`state_versions`), `velkgram/accounts/adapters/postgres/{tables.py,users.py}`, `velkgram/shared/adapters/postgres/signal.py` (polling signal on the engine).
- Modify: `velkgram/shared/migrate.py` (add `upgrade_head(engine)`; the old function stays until Task 12), the contract tests for users and the change signal (add the `postgres` param).
- Tests: `tests/shared/test_alembic_drift.py` (runs the migrations, then `compare_metadata` against the union of module `MetaData`; fails on any difference).

**Interfaces (produces):**
- Revisions `0001_shared_state_versions`, `0002_accounts_users`. `users.username` uniqueness via a unique index on `lower(username)`.
- A helper `MetadataRegistry` in `shared` where each module registers its `MetaData` (the drift test and `env.py` read it).

- [ ] Red tests: contract suites for users and the change signal pass on `postgres`; case-insensitive duplicate username is rejected; the drift test is green.
- [ ] Implement, run the full checks, commit: `feat(db): add Alembic, shared and accounts on Postgres`.

### Task 4: channels and wishlist
**Files:**
- Create: `velkgram/channels/adapters/postgres/`, `velkgram/wishlist/adapters/postgres/` (`tables.py` and repos); revisions `0003_channels`, `0004_wishlist` (include the owner column from SQLite migration `002_wish_owner`).
- Modify: the channels and wishlist contract suites (add `postgres`).

- [ ] Red tests: every existing contract test passes on `postgres`, plus: `channel_id` and message ids above 2^31 round-trip (BIGINT); concurrent insert of the same wish name by one owner does not create two rows.
- [ ] Implement, run the full checks, commit: `feat(db): channels and wishlist on Postgres`.

### Task 5: ingestion
**Files:**
- Create: `velkgram/ingestion/adapters/postgres/`; revision `0005_ingestion`.
- Modify: ingestion contract suites.

- [ ] Red tests: contract suites on `postgres`; duplicate `(channel, message_id)` is ignored through `ON CONFLICT DO NOTHING` and the store reports it from `rowcount`; two concurrent inserts of the same post yield one row and one "new" result.
- [ ] Implement, run the full checks, commit: `feat(db): ingestion on Postgres`.

### Task 6: alerting
**Files:**
- Create: `velkgram/alerting/adapters/postgres/` (alerts log, notifier state, push subscriptions, coupon alerts); revisions `0006_alerting` (covers SQLite `001`-`003`) and `0007_push_subscriptions`.
- Modify: alerting contract suites.

- [ ] Red tests: contract suites on `postgres`; the push per-user cap of 10 holds under two concurrent adds (the cap and the upsert in one statement or under `FOR UPDATE` on the user's rows); dedup of an alert for the same `(user, wish, offer)` under concurrency sends once.
- [ ] Implement, run the full checks, commit: `feat(db): alerting on Postgres`.

### Task 7: offers, part 1 (tables, writes, links, images)
**Files:**
- Create: `velkgram/offers/adapters/postgres/{tables.py,repo.py,links.py,images.py}`; revisions `0008_offers` (folds SQLite `001`-`011` into the final shape, as `boolean`, `timestamptz`, `jsonb` for `coupons`, `BIGINT` ids; keep every index that still serves a query, drop `coupon_matches`), `0009_product_links`, `0010_post_images`.
- Modify: offers contract suites for writes, links and images.

- [ ] Red tests: contract suites on `postgres`; `product_links` and `post_images` keep their uniqueness; `INSERT OR IGNORE` call sites become `ON CONFLICT DO NOTHING` with `rowcount`; `lastrowid` call sites use `RETURNING`.
- [ ] Each folded index is justified in a comment by the query that uses it; run `EXPLAIN` on the three paging queries at 50k offers and note that no sequential scan appears.
- [ ] Implement, run the full checks, commit: `feat(db): offers storage on Postgres`.

### Task 8: offers, part 2 (queries and search)
**Files:**
- Create: `velkgram/offers/adapters/postgres/queries.py`, `velkgram/offers/adapters/postgres/search.py`; revision `0011_offers_search` (`unaccent` extension, generated `tsvector`, GIN index, a `simple` configuration with `unaccent`).
- Modify: offers query contract suites; the `slow` volume tests.
- Tests: `tests/offers/test_search_parity.py` (golden queries).

**Interfaces (produces):**
- The search query builder: every token sanitized (letters, digits only after normalization), joined with `&`, last token with `:*`; empty or all-punctuation input returns no filter, like `fts_query()` today.
- The same-product 24 h collapse and the coupon filter (`jsonb_array_elements_text`) behave as before.

- [ ] Red tests: a golden file of queries (diacritics `pao`/`pão`, prefix `not` matches `notebook`, `iphone 15`, punctuation, very long input, SQL-looking input) with the expected offer ids computed once from the SQLite implementation on the same data, committed as a fixture.
- [ ] Red tests: all `queries` contract tests on `postgres`, including the 24 h collapse at the boundary and coupons with invalid JSON (none after the copy).
- [ ] Run the `slow` suite on `postgres`; the 50k-offer paging queries stay within the budgets already asserted there.
- [ ] Implement, run the full checks, commit: `feat(db): offers queries and search on Postgres`.

### Task 9: wiring, web and CLI
**Files:**
- Modify: `velkgram/apps/web/deps.py` (yield a `Connection` per request), the web routers (type with `sqlalchemy.Connection`), `velkgram/apps/collector/main.py`, `velkgram/apps/healthcheck.py`, `velkgram/apps/cli.py`, `velkgram/apps/serve.py`.
- Create: `velkgram/apps/storage.py` (the only place that picks adapters: `DATABASE_URL` set means Postgres, otherwise SQLite until Task 12).

**Interfaces (produces):**
- `velkgram migrate` runs `alembic upgrade head` when `DATABASE_URL` is set.
- The healthcheck queries Postgres with a short timeout and never blocks the collector.

- [ ] Red tests: `apps` tests (web, collector wiring, healthcheck, CLI) run against `postgres`; one end-to-end test: post ingested, offer built, alert sent, page shows it.
- [ ] Review every `transaction` usage for races (Review Focus 1) and list the ones changed in the commit body.
- [ ] Implement, run the full checks, commit: `feat(db): wire the apps to Postgres`.

### Task 10: `migrate-data`
**Files:**
- Create: `velkgram/apps/migrate_data.py` (the only module that reads SQLite after this plan; uses `sqlite3` read-only via `file:...?mode=ro`).
- Modify: `velkgram/apps/cli.py`.
- Tests: `tests/apps/test_migrate_data.py` with a small SQLite fixture and the 50k-offer builder.

**Interfaces (produces):**
- `velkgram migrate-data --from PATH [--force-truncate]`: refuses a non-empty target; one Postgres transaction; table order from foreign keys and module ownership; conversions per the spec table; resets every sequence with `setval`; prints counts and checksums per table; non-zero exit and rollback on any mismatch. Idempotent when re-run after `--force-truncate`.
- Output never contains `DATABASE_URL` or row contents.

- [ ] Red tests: round trip on a seeded SQLite (all tables, ids above 2^31, invalid JSON in `coupons`, ISO timestamps with and without offset, `COLLATE NOCASE` usernames that collide after lowering are reported and abort); counts and checksums match; a second run without `--force-truncate` refuses.
- [ ] Red test: after the copy, new inserts get ids above the maximum copied id.
- [ ] Time the 50k-offer copy and put the figure in the commit body.
- [ ] Implement, run the full checks, commit: `feat(db): add the SQLite to Postgres data copy`.

### Task 11: pg_dump backup job
**Files:**
- Create: `velkgram/apps/backup.py`, a `velkgram backup` command; `docs/runbook-backup.md`.
- Modify: `Dockerfile` (`postgresql-client` for the server's major version), `pyproject.toml`/`uv.lock` for the storage client, `.env.example`, `README.md`.

- [ ] **First ask the user** to confirm the destination (R2, B2 or other) and the scheduler (Railway cron service or a supervisor thread); record the answer in the spec's Decisions and remove the open question.
- [ ] Red tests with a fake uploader and a fake `pg_dump` runner (no network, no real `pg_dump`): dump streamed to the uploader, retention keeps the last N, a failed dump never deletes older backups, credentials never reach logs or exception text.
- [ ] A restore test (documented, runnable by hand): restore the latest dump into a scratch database and compare table counts; add the steps to the runbook.
- [ ] Implement, run the full checks, commit: `feat(backup): add a pg_dump backup job`.

### Task 12: cutover support and SQLite removal
**Files:**
- Modify: delete `*/adapters/sqlite/`, `*/migrations/*.sql`, `shared/migrate.py` (old runner) and the `sqlite` param from every contract suite, in this order; keep `apps/migrate_data.py` for one release. Update `pyproject.toml` importlinter contracts, `CLAUDE.md` (stack, checks), the four project skills' migration notes, `README.md`, `docs/superpowers/specs/2026-11-04-velkgram-design.md` storage sections.
- **Do this task only after the user confirms the production cutover worked.** Before that, stop after Task 11 and give the user the cutover steps from the spec.

- [ ] Red test: `lint-imports` fails if `sqlite3` is imported outside `apps/migrate_data.py`.
- [ ] Remove, run the full checks, commit: `refactor(db): remove the SQLite adapters`.
- [ ] Update the docs; commit: `docs: Postgres is the storage`.

---

## Out of scope
Async, `/api/v1`, the React front, LISTEN/NOTIFY, pgbouncer, splitting web and collector.
