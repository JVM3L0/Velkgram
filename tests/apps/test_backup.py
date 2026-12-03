"""The pg_dump backup job: ordering, retention, and that no credential leaks."""

import subprocess
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from velkgram.apps.backup import (
    BackupError,
    PgDumpTool,
    S3BackupStore,
    backup_key,
    pg_environment,
    run_backup,
)
from velkgram.apps.cli import main as cli_main
from velkgram.shared.config import Settings, load_settings

NOW = datetime(2026, 12, 4, 3, 0, 5, tzinfo=UTC)
PREFIX = "velkgram/"
URL = "postgresql+psycopg://app:s3cr3t-pw@db.railway.internal:5432/railway?sslmode=require"


class FakeTool:
    def __init__(self, *, size: int = 10, dump_error: bool = False, verify_error: bool = False):
        self.size, self.dump_error, self.verify_error = size, dump_error, verify_error
        self.calls: list[str] = []

    def dump(self, target: Path) -> None:
        self.calls.append("dump")
        if self.dump_error:
            raise BackupError("pg_dump failed: boom")
        target.write_bytes(b"x" * self.size)

    def verify(self, dump: Path) -> None:
        self.calls.append("verify")
        if self.verify_error:
            raise BackupError("pg_restore --list failed: bad")


class FakeStore:
    def __init__(self, existing: list[str] | None = None, *, upload_error: bool = False):
        self.objects = list(existing or [])
        self.upload_error = upload_error
        self.uploaded: list[tuple[str, bytes]] = []
        self.deleted: list[str] = []

    def upload(self, path: Path, key: str) -> None:
        if self.upload_error:
            raise ConnectionError("endpoint https://s3.example refused")
        self.uploaded.append((key, path.read_bytes()))
        self.objects.append(key)

    def keys(self, prefix: str) -> list[str]:
        return [k for k in self.objects if k.startswith(prefix)]

    def delete(self, keys: Sequence[str]) -> None:
        self.deleted.extend(keys)
        self.objects = [k for k in self.objects if k not in keys]


def _old(n: int) -> list[str]:
    return [backup_key(PREFIX, datetime(2026, 11, d, 3, 0, 0, tzinfo=UTC)) for d in range(1, n + 1)]


def test_the_key_sorts_by_time() -> None:
    assert backup_key(PREFIX, NOW) == "velkgram/velkgram-20261204T030005Z.dump"
    assert sorted(_old(12)) == _old(12)


def test_a_backup_dumps_verifies_uploads_then_prunes_to_keep() -> None:
    tool, store = FakeTool(), FakeStore(_old(5))
    key, deleted = run_backup(tool, store, prefix=PREFIX, keep=3, now=NOW)
    assert tool.calls == ["dump", "verify"]
    assert store.uploaded == [(key, b"x" * 10)]
    assert sorted(store.objects) == sorted([*_old(5)[-2:], key])
    assert deleted == _old(5)[:3]


def test_nothing_is_pruned_below_the_keep_count() -> None:
    store = FakeStore(_old(2))
    _, deleted = run_backup(FakeTool(), store, prefix=PREFIX, keep=14, now=NOW)
    assert deleted == [] and len(store.objects) == 3


@pytest.mark.parametrize(
    "tool",
    [FakeTool(dump_error=True), FakeTool(size=0), FakeTool(verify_error=True)],
    ids=["dump fails", "empty dump", "dump does not verify"],
)
def test_a_bad_dump_uploads_nothing_and_deletes_nothing(tool: FakeTool) -> None:
    store = FakeStore(_old(5))
    with pytest.raises(BackupError):
        run_backup(tool, store, prefix=PREFIX, keep=1, now=NOW)
    assert store.uploaded == [] and store.deleted == [] and len(store.objects) == 5


def test_a_failed_upload_deletes_nothing_and_hides_the_cause() -> None:
    store = FakeStore(_old(5), upload_error=True)
    with pytest.raises(BackupError) as caught:
        run_backup(FakeTool(), store, prefix=PREFIX, keep=1, now=NOW)
    assert "ConnectionError" in str(caught.value) and "s3.example" not in str(caught.value)
    assert store.deleted == []


def test_other_objects_under_the_prefix_are_never_pruned() -> None:
    store = FakeStore([*_old(3), "velkgram/notes.txt"])
    run_backup(FakeTool(), store, prefix=PREFIX, keep=1, now=NOW)
    assert "velkgram/notes.txt" in store.objects


def test_pg_environment_carries_the_connection_and_not_the_argv() -> None:
    env = pg_environment(URL, {"PATH": "/bin"})
    assert env["PGHOST"] == "db.railway.internal" and env["PGPORT"] == "5432"
    assert env["PGUSER"] == "app" and env["PGPASSWORD"] == "s3cr3t-pw"
    assert env["PGDATABASE"] == "railway" and env["PGSSLMODE"] == "require"
    assert env["PATH"] == "/bin"


def _fake_run(
    monkeypatch: pytest.MonkeyPatch, *, returncode: int = 0, stderr: bytes = b""
) -> list[Any]:
    seen: list[Any] = []

    def run(args: list[str], **kw: Any) -> subprocess.CompletedProcess[bytes]:
        seen.append((args, kw))
        return subprocess.CompletedProcess(args, returncode, b"", stderr)

    monkeypatch.setattr(subprocess, "run", run)
    return seen


def test_pg_dump_is_run_without_the_password_in_its_arguments(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    seen = _fake_run(monkeypatch)
    PgDumpTool(URL, {}).dump(tmp_path / "x.dump")
    args, kw = seen[0]
    assert args[0] == "pg_dump" and "--format=custom" in args and "--no-owner" in args
    assert not any("s3cr3t-pw" in a or "railway.internal" in a for a in args)
    assert kw["env"]["PGPASSWORD"] == "s3cr3t-pw" and kw["check"] is False


def test_a_failing_tool_reports_its_last_line_with_the_password_scrubbed(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _fake_run(monkeypatch, returncode=1, stderr=b"warn\nFATAL: bad password s3cr3t-pw for app\n")
    with pytest.raises(BackupError) as caught:
        PgDumpTool(URL, {}).dump(tmp_path / "x.dump")
    assert "s3cr3t-pw" not in str(caught.value) and "FATAL" in str(caught.value)


def test_a_missing_pg_dump_binary_says_what_to_install(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def run(*_a: Any, **_k: Any) -> None:
        raise FileNotFoundError

    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(BackupError, match="postgresql-client"):
        PgDumpTool(URL, {}).dump(tmp_path / "x.dump")


class StubS3:
    def __init__(self) -> None:
        self.uploads: list[tuple[str, str, str]] = []
        self.deletes: list[list[str]] = []

    def upload_file(self, path: str, bucket: str, key: str) -> None:
        self.uploads.append((path, bucket, key))

    def get_paginator(self, _name: str) -> "StubS3":
        return self

    def paginate(self, Bucket: str, Prefix: str) -> list[dict[str, Any]]:
        return [{"Contents": [{"Key": f"{Prefix}a"}]}, {}, {"Contents": [{"Key": f"{Prefix}b"}]}]

    def delete_objects(self, Bucket: str, Delete: dict[str, Any]) -> None:
        self.deletes.append([o["Key"] for o in Delete["Objects"]])


def _settings() -> Settings:
    return load_settings(
        {
            "DATABASE_URL": URL,
            "BACKUP_S3_BUCKET": "bk",
            "BACKUP_S3_ACCESS_KEY_ID": "AKIA",
            "BACKUP_S3_SECRET_ACCESS_KEY": "shh",
        }
    )


def test_the_s3_store_uploads_lists_pages_and_deletes_in_chunks(tmp_path: Path) -> None:
    stub = StubS3()
    store = S3BackupStore(_settings(), stub)  # type: ignore[arg-type]
    store.upload(tmp_path / "f.dump", "velkgram/f.dump")
    assert stub.uploads == [(str(tmp_path / "f.dump"), "bk", "velkgram/f.dump")]
    assert store.keys("velkgram/") == ["velkgram/a", "velkgram/b"]
    store.delete([f"k{i}" for i in range(1500)])
    assert [len(c) for c in stub.deletes] == [1000, 500]


def test_settings_read_the_backup_variables_and_hide_the_secrets() -> None:
    s = _settings()
    assert s.backup_configured and s.backup_keep == 14 and s.backup_prefix == "velkgram/"
    assert "shh" not in repr(s) and "AKIA" not in repr(s)
    assert not load_settings({"DATABASE_URL": URL}).backup_configured
    with pytest.raises(ValueError, match="BACKUP_KEEP"):
        load_settings({"BACKUP_KEEP": "0"})


def test_the_cli_refuses_to_run_without_its_settings(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for name in ("DATABASE_URL", "BACKUP_S3_BUCKET"):
        monkeypatch.delenv(name, raising=False)
    assert cli_main(["backup"]) == 2
    assert "BACKUP_S3_BUCKET" in capsys.readouterr().err
