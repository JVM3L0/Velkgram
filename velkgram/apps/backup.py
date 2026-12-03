"""`velkgram backup`: a pg_dump of the Postgres database, kept in an S3-compatible bucket.

Railway Hobby has no native Postgres backups, so this job is the safety net. A dump is written to
a temporary file, checked with `pg_restore --list`, uploaded, and only then are the oldest
backups beyond BACKUP_KEEP deleted: a failed dump or upload never removes an older backup.
Credentials reach `pg_dump` through its environment, never its arguments or the logs.
"""

import logging
import os
import subprocess
import tempfile
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from sqlalchemy.engine import make_url

from velkgram.shared.config import Settings

if TYPE_CHECKING:
    from mypy_boto3_s3.client import S3Client

log = logging.getLogger(__name__)

_NAME_FORMAT = "%Y%m%dT%H%M%SZ"
_SUFFIX = ".dump"
_RESTORE_CHECK_TIMEOUT_S = 300
_DUMP_TIMEOUT_S = 3600


class BackupError(Exception):
    """The backup did not complete; the message never carries a credential."""


class DumpTool(Protocol):
    def dump(self, target: Path) -> None: ...

    def verify(self, dump: Path) -> None: ...


class BackupStore(Protocol):
    def upload(self, path: Path, key: str) -> None: ...

    def keys(self, prefix: str) -> list[str]: ...

    def delete(self, keys: Sequence[str]) -> None: ...


def pg_environment(database_url: str, base: Mapping[str, str]) -> dict[str, str]:
    """`PG*` variables for pg_dump, so the password is not on its command line."""
    url = make_url(database_url)
    env = dict(base)
    for name, value in (
        ("PGHOST", url.host),
        ("PGPORT", str(url.port) if url.port else None),
        ("PGUSER", url.username),
        ("PGPASSWORD", url.password),
        ("PGDATABASE", url.database),
        ("PGSSLMODE", url.query.get("sslmode")),
    ):
        if isinstance(value, str) and value:
            env[name] = value
    return env


class PgDumpTool:
    def __init__(self, database_url: str, environ: Mapping[str, str] | None = None) -> None:
        self._env = pg_environment(database_url, environ if environ is not None else os.environ)
        self._secret = make_url(database_url).password or ""

    def _run(self, args: list[str], timeout: int, what: str) -> None:
        try:
            done = subprocess.run(
                args, env=self._env, capture_output=True, timeout=timeout, check=False
            )
        except FileNotFoundError:
            raise BackupError(f"{args[0]} is not installed (add postgresql-client)") from None
        except subprocess.TimeoutExpired:
            raise BackupError(f"{what} timed out") from None
        if done.returncode != 0:
            # stderr can echo connection details, so only its first line's tail is kept
            tail = done.stderr.decode("utf-8", "replace").strip().splitlines()[-1:]
            message = " ".join(tail)[:200]
            if self._secret:
                message = message.replace(self._secret, "***")
            raise BackupError(f"{what} failed: {message}")

    def dump(self, target: Path) -> None:
        self._run(
            ["pg_dump", "--format=custom", "--no-owner", "--no-acl", f"--file={target}"],
            _DUMP_TIMEOUT_S,
            "pg_dump",
        )

    def verify(self, dump: Path) -> None:
        self._run(
            ["pg_restore", "--list", str(dump)], _RESTORE_CHECK_TIMEOUT_S, "pg_restore --list"
        )


class S3BackupStore:
    def __init__(self, settings: Settings, client: "S3Client | None" = None) -> None:
        assert settings.backup_s3_bucket is not None
        self._bucket = settings.backup_s3_bucket
        if client is None:
            import boto3

            client = boto3.client(
                "s3",
                endpoint_url=settings.backup_s3_endpoint,
                region_name=settings.backup_s3_region,
                aws_access_key_id=settings.backup_s3_access_key_id,
                aws_secret_access_key=settings.backup_s3_secret_access_key,
            )
        self._client = client

    def upload(self, path: Path, key: str) -> None:
        self._client.upload_file(str(path), self._bucket, key)

    def keys(self, prefix: str) -> list[str]:
        found: list[str] = []
        paginator = self._client.get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=self._bucket, Prefix=prefix):
            found.extend(obj["Key"] for obj in page.get("Contents", []) if "Key" in obj)
        return found

    def delete(self, keys: Sequence[str]) -> None:
        for start in range(0, len(keys), 1000):
            chunk = keys[start : start + 1000]
            self._client.delete_objects(
                Bucket=self._bucket, Delete={"Objects": [{"Key": k} for k in chunk]}
            )


def backup_key(prefix: str, now: datetime) -> str:
    return f"{prefix}velkgram-{now.strftime(_NAME_FORMAT)}{_SUFFIX}"


def run_backup(
    tool: DumpTool, store: BackupStore, *, prefix: str, keep: int, now: datetime
) -> tuple[str, list[str]]:
    """Dump, check, upload, then prune. Returns the new key and the keys that were deleted."""
    key = backup_key(prefix, now)
    with tempfile.TemporaryDirectory(prefix="velkgram-backup-") as tmp:
        dump = Path(tmp) / "backup.dump"
        tool.dump(dump)
        if not dump.is_file() or dump.stat().st_size == 0:
            raise BackupError("pg_dump produced an empty file")
        tool.verify(dump)
        try:
            store.upload(dump, key)
        except Exception as exc:
            raise BackupError(f"upload failed ({type(exc).__name__})") from None
    try:
        existing = sorted(k for k in store.keys(prefix) if k.endswith(_SUFFIX))
        stale = existing[:-keep] if len(existing) > keep else []
        if key in stale:  # clock skew: never delete what was just written
            stale.remove(key)
        if stale:
            store.delete(stale)
    except Exception as exc:  # the backup itself is safe; pruning is retried next time
        log.warning("backup_prune_failed", extra={"error": type(exc).__name__})
        return key, []
    return key, stale
