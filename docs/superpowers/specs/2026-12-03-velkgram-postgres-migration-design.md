# Postgres migration

Date: 2026-12-03. Plan: `docs/superpowers/plans/2026-12-03-velkgram-postgres-migration.md`. Status: implemented through the backup job; SQLite removal and the production cutover are pending.

## Goal
Move storage from SQLite to Postgres (SQLAlchemy Core + Alembic) as the base for ten real users, a later async layer and a separate front. Behaviour does not change: same alerts, same pages, same search results.

## Decisions
- **Postgres on Railway**, a second service reached over private networking (`*.railway.internal`), configured by `DATABASE_URL`.
- **SQLAlchemy Core, no ORM.** Queries stay explicit SQL-shaped code inside adapters; domain and services never import `sqlalchemy`. **psycopg 3, sync engine.** Async (asyncpg) is a later, separate effort, bottom-up and one module at a time; the ports already isolate it.
- **Alembic, one linear history**, hand-written revisions (no autogenerate output committed unreviewed). The per-module `.sql` files and `shared/migrate.py` (`schema_migrations`) are retired at cutover. `Table`/`MetaData` objects live per module in `<module>/adapters/postgres/tables.py`, not in a central file, so table ownership (rule 5) holds. A drift test compares the migrated schema with the union of those `MetaData` using `compare_metadata`.
- **Tests run on real Postgres only.** No SQLite dialect support in the new code. Contract suites gain a `postgres` param first; `sqlite` is deleted after cutover.
- **Short stop-the-world cutover**, not dual running. Rollback is redeploying the previous commit (the SQLite volume is untouched); writes made after cutover are lost on rollback.
- **No SQLite backup in the meantime** (the user's call). A `pg_dump` job is a required task, because Railway Hobby has no native Postgres backups.
- **Front and `/api/v1` come after this**, then async. Nothing here depends on them.

## Translation rules (SQLite to Postgres)
| SQLite construct | Postgres |
|---|---|
| `offers_fts` FTS5 (`unicode61 remove_diacritics 2`, external content, 3 triggers); `fts_query()` quotes each token and prefix-matches the last | `simple` text-search config with `unaccent`, a generated `tsvector` column + GIN index; the query is built with `to_tsquery` and `:*` on the last token only. Not `websearch_to_tsquery` (no prefix) and not the `portuguese` stemmer (changes results). A golden-query parity test runs on a realistic data set. |
| Telegram channel ids (`-100...`), message ids | `BIGINT` |
| `INSERT OR IGNORE` (3 places) | `ON CONFLICT DO NOTHING`; use `rowcount`, not `total_changes` |
| `lastrowid` (4 places) | `RETURNING id` |
| `strftime`, `julianday` (24 h same-product collapse in `offers`) | `timestamptz` and interval arithmetic |
| `json_each(json_valid(o.coupons))` | `jsonb` + `jsonb_array_elements_text`; invalid JSON becomes `NULL` in the data copy |
| `username ... COLLATE NOCASE` unique | unique index on `lower(username)` (no extension needed) |
| 0/1 flag columns (`deleted`, `comparable`, `has_photo`, ...) | `boolean` |
| ISO text timestamps (`to_iso`/`from_iso`, duplicated per adapter) | `timestamptz`; one shared helper pair stays only for the data copy |
| `BEGIN IMMEDIATE` in `shared/db.transaction` (one writer at a time) | normal MVCC transactions. Every check-then-act block is reviewed for races and given a unique constraint, `ON CONFLICT` or `FOR UPDATE`. |
| autoincrement ids | `identity` columns; sequences are `setval`'d after the bulk copy |
| `PollingChangeSignal` polling `state_versions` | unchanged. LISTEN/NOTIFY is an optional follow-up. |

## Design
- `shared/db.py` builds a SQLAlchemy `Engine` from `DATABASE_URL` (pool sized for web + collector + enricher threads) and a `transaction(engine)` context manager. `apps/web/deps.get_conn` yields a `Connection` per request; the routers type it with `sqlalchemy.Connection` instead of `sqlite3.Connection`.
- Each module gets `adapters/postgres/` implementing the same ports; the existing contract suites must pass unchanged. `offers/adapters/postgres/queries.py` is the hard part (the SQLite one is 647 lines): it is split across tasks.
- `velkgram migrate` runs `alembic upgrade head` programmatically. `velkgram serve` keeps "migrate, then collector + web".
- `velkgram migrate-data --from <sqlite path>`: opens SQLite read-only, copies table by table in dependency order inside one Postgres transaction, is idempotent (refuses a non-empty target unless `--force-truncate`), converts types per the table above, resets sequences, then verifies row counts and a per-table checksum before committing.
- Imports: `importlinter` contracts forbid `sqlalchemy` and `psycopg` in `*/domain` and `*/services` (like `sqlite3` today). The data-copy command and `sqlite3` live only in `apps/` for one release, then go.
- CI: a Postgres service container; tests create one database per xdist worker (template database + `CREATE DATABASE ... TEMPLATE`, or one schema per worker) so `--dist loadfile` and the 50k-offer `slow` run stay parallel.
- `Dockerfile`: add `postgresql-client` matching the server major version, for `pg_dump`.

## Cutover
1. Create the Railway Postgres service; set `DATABASE_URL` on the app service (not yet deployed with it).
2. `alembic upgrade head` on the empty database.
3. Stop `serve` (scale to zero or stop the deployment).
4. Run `velkgram migrate-data --from /app/data/velkgram.db` in the Railway shell; check the printed counts and checksums.
5. Deploy the commit that reads `DATABASE_URL`; smoke test: login, alerts page, search, one push/Telegram test alert, a collector cycle.
6. Take the first `pg_dump` by hand and run the restore test.
7. Keep the SQLite file on the volume for one week, then delete it.

## Decisions taken while implementing
- **Backup destination: any S3-compatible bucket** (Cloudflare R2, Backblaze B2, AWS S3), through `boto3`, configured only by `BACKUP_S3_*` variables, so changing provider is a config change. The user asked for the tasks to proceed without questions, so the spec's own default was used; confirm or change it before the first real backup.
- **Backup scheduling: a Railway cron service** running `velkgram backup` (isolated from the app, exits when done). Setup and restore steps are in `docs/runbook-backup.md`.

## Open question
- **Service split:** web and collector as two Railway services becomes possible once the data is in Postgres (the shared volume was the reason for one service). Out of scope here; revisit after the cutover.

## Not covered
Async, `/api/v1`, the React front, LISTEN/NOTIFY, connection pooling outside the engine (pgbouncer), read replicas.
