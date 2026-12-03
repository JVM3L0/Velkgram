# Backup and restore (Postgres)

Railway Hobby has no native Postgres backups, so `velkgram backup` is the safety net. It runs
`pg_dump --format=custom` over the private network, checks the file with `pg_restore --list`,
uploads it to an S3-compatible bucket and keeps the newest `BACKUP_KEEP` dumps. A failed dump or
upload never deletes an older backup.

## Setup
1. Create a bucket and an access key limited to it (Cloudflare R2, Backblaze B2 or any S3 API).
   Give the key write, list and delete rights on that bucket only.
2. Variables (in the service that runs the job; see the README table):
   `DATABASE_URL`, `BACKUP_S3_ENDPOINT` (empty for AWS S3), `BACKUP_S3_BUCKET`,
   `BACKUP_S3_ACCESS_KEY_ID`, `BACKUP_S3_SECRET_ACCESS_KEY`, optional `BACKUP_S3_REGION`
   (default `auto`, right for R2), `BACKUP_PREFIX` (default `velkgram/`), `BACKUP_KEEP` (default 14).
3. Schedule it. The preferred way is a second Railway service from the same repo whose start
   command is `velkgram backup` and whose cron schedule is `0 6 * * *` (daily, 03:00 in Brasilia).
   The cron service exits when done, so it costs next to nothing and cannot slow the app. A thread
   inside `velkgram serve` is not used: a crash or deploy of the app would skip the backup.
4. Run `velkgram backup` once by hand (`railway ssh` or the cron service's "run now") and check
   that a `velkgram-<timestamp>.dump` object appears.

`pg_dump` must be the same major version as the server or newer; the image installs Debian's
`postgresql-client`. If Railway upgrades Postgres past it, `velkgram backup` fails with a version
mismatch message: bump the client in the `Dockerfile`.

## Restore test (do it once after setup, then after any Postgres major upgrade)
Never restore over production to test. Use a scratch database:

```bash
# 1. download the newest dump from the bucket (R2/B2 dashboard, or `aws s3 cp` with --endpoint-url)
# 2. create an empty scratch database and restore into it
createdb -h HOST -U USER velkgram_restore_test
pg_restore --no-owner --no-acl -h HOST -U USER -d velkgram_restore_test velkgram-<timestamp>.dump
# 3. compare with production
psql -h HOST -U USER -d velkgram_restore_test -c "select count(*) from offers" \
     -c "select count(*) from messages" -c "select count(*) from users"
# 4. drop it
dropdb -h HOST -U USER velkgram_restore_test
```

The restore also brings back the `unaccent` extension, the `vg_simple` search configuration and
the generated `search` column, so the feed search works on the restored copy. This round trip was
checked on Postgres 16 (counts equal, `search` populated).

## Restoring for real
1. Stop `velkgram serve` (scale the app service to zero).
2. Create an empty database (a new Railway Postgres service, or drop and recreate the schema).
3. `pg_restore --no-owner --no-acl -d "$DATABASE_URL" <dump>`.
4. Point `DATABASE_URL` at it, run `velkgram migrate` (no-op when the dump is current), start the app.
Writes made after the dump's timestamp are lost: the schedule bounds that window to one day.
