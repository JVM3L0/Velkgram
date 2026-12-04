"""Environment-backed settings."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


@dataclass(frozen=True)
class Settings:
    tg_api_id: int | None = None
    tg_api_hash: str | None = None
    tg_session: str | None = None
    db_path: Path = Path("./data/velkgram.db")
    database_url: str | None = None  # Postgres; unset keeps SQLite until the cutover
    notifier: Literal["log", "telegram"] = "log"
    alert_bot_token: str | None = None
    alert_chat_id: int | None = None
    web_password_hash: str | None = None
    web_secret_key: str | None = None
    web_https_only: bool = False
    web_api_docs: bool = False  # serves /api/v1/docs (Swagger UI); off in production
    web_dist: Path | None = None  # the built React front to serve; unset: none is served
    vapid_private_key: str | None = None
    vapid_public_key: str | None = None
    vapid_subject: str | None = None  # `mailto:` or `https:` contact for push services
    log_level: str = "INFO"
    retention_days: int = 90
    images_dir: Path | None = None  # unset: `images` next to the database
    images_max_mb: int = 1024
    backup_s3_endpoint: str | None = None  # S3-compatible (Cloudflare R2, Backblaze B2, AWS S3)
    backup_s3_bucket: str | None = None
    backup_s3_access_key_id: str | None = None
    backup_s3_secret_access_key: str | None = None
    backup_s3_region: str = "auto"
    backup_prefix: str = "velkgram/"
    backup_keep: int = 14
    app_timezone: ZoneInfo = field(default_factory=lambda: ZoneInfo("America/Sao_Paulo"))

    @property
    def images_path(self) -> Path:
        """Where the post picture copies live: IMAGES_DIR, else next to the database."""
        return self.images_dir or self.db_path.parent / "images"

    @property
    def push_enabled(self) -> bool:
        """Web Push needs the whole VAPID trio; a partial set leaves it off."""
        return bool(self.vapid_private_key and self.vapid_public_key and self.vapid_subject)

    @property
    def backup_configured(self) -> bool:
        """`velkgram backup` needs the database and the whole bucket credential set."""
        return bool(
            self.database_url
            and self.backup_s3_bucket
            and self.backup_s3_access_key_id
            and self.backup_s3_secret_access_key
        )

    def __repr__(self) -> str:
        def mask(value: str | None) -> str:
            return "None" if value is None else "'***'"

        return (
            f"Settings(tg_api_id={self.tg_api_id!r}, tg_api_hash={mask(self.tg_api_hash)}, "
            f"tg_session={mask(self.tg_session)}, db_path={self.db_path!r}, "
            f"database_url={mask(self.database_url)}, "
            f"notifier={self.notifier!r}, alert_bot_token={mask(self.alert_bot_token)}, "
            f"alert_chat_id={self.alert_chat_id!r}, "
            f"web_password_hash={mask(self.web_password_hash)}, "
            f"web_secret_key={mask(self.web_secret_key)}, web_https_only={self.web_https_only}, "
            f"web_api_docs={self.web_api_docs}, "
            f"vapid_private_key={mask(self.vapid_private_key)}, "
            f"vapid_public_key={self.vapid_public_key!r}, vapid_subject={self.vapid_subject!r}, "
            f"log_level={self.log_level!r}, "
            f"retention_days={self.retention_days}, images_dir={self.images_dir!r}, "
            f"images_max_mb={self.images_max_mb}, "
            f"backup_s3_endpoint={self.backup_s3_endpoint!r}, "
            f"backup_s3_bucket={self.backup_s3_bucket!r}, "
            f"backup_s3_access_key_id={mask(self.backup_s3_access_key_id)}, "
            f"backup_s3_secret_access_key={mask(self.backup_s3_secret_access_key)}, "
            f"backup_prefix={self.backup_prefix!r}, backup_keep={self.backup_keep}, "
            f"app_timezone={self.app_timezone.key!r})"
        )


def normalize_database_url(url: str) -> str:
    """Point a plain `postgres://` or `postgresql://` URL at the psycopg 3 driver."""
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix) :]
    return url


def _value(env: Mapping[str, str], key: str, default: str) -> str:
    """Empty or whitespace-only values count as unset."""
    return (env.get(key) or "").strip() or default


def _retention_days(env: Mapping[str, str]) -> int:
    raw = _value(env, "RETENTION_DAYS", "90")
    try:
        days = int(raw)
    except ValueError:
        raise ValueError(f"RETENTION_DAYS must be an integer: {raw}") from None
    if days < 30:
        raise ValueError(f"RETENTION_DAYS must be at least 30: {days}")
    return days


def _images_max_mb(env: Mapping[str, str]) -> int:
    raw = _value(env, "IMAGES_MAX_MB", "1024")
    try:
        mb = int(raw)
    except ValueError:
        raise ValueError(f"IMAGES_MAX_MB must be an integer: {raw}") from None
    if mb < 16:
        raise ValueError(f"IMAGES_MAX_MB must be at least 16: {mb}")
    return mb


def _backup_keep(env: Mapping[str, str]) -> int:
    raw = _value(env, "BACKUP_KEEP", "14")
    try:
        keep = int(raw)
    except ValueError:
        raise ValueError(f"BACKUP_KEEP must be an integer: {raw}") from None
    if keep < 1:
        raise ValueError(f"BACKUP_KEEP must be at least 1: {keep}")
    return keep


def _app_timezone(env: Mapping[str, str]) -> ZoneInfo:
    name = _value(env, "APP_TIMEZONE", "America/Sao_Paulo")
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError(f"unknown APP_TIMEZONE: {name}") from exc


def _alert_chat_id(env: Mapping[str, str]) -> int | None:
    raw = _value(env, "ALERT_CHAT_ID", "")
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        raise ValueError("ALERT_CHAT_ID must be an integer") from None


def load_settings(env: Mapping[str, str]) -> Settings:
    raw_notifier = _value(env, "NOTIFIER", "log")
    notifier: Literal["log", "telegram"]
    if raw_notifier == "log":
        notifier = "log"
    elif raw_notifier == "telegram":
        notifier = "telegram"
    else:
        raise ValueError(f"unknown NOTIFIER: {raw_notifier}")
    token = _value(env, "ALERT_BOT_TOKEN", "") or None
    if notifier == "telegram" and token is None:
        raise ValueError("ALERT_BOT_TOKEN is required when NOTIFIER=telegram")
    api_id = env.get("TG_API_ID")
    db_path = Path(_value(env, "DB_PATH", "./data/velkgram.db"))
    return Settings(
        tg_api_id=int(api_id) if api_id else None,
        tg_api_hash=env.get("TG_API_HASH") or None,
        tg_session=env.get("TG_SESSION") or None,
        db_path=db_path,
        database_url=normalize_database_url(url)
        if (url := _value(env, "DATABASE_URL", ""))
        else None,
        notifier=notifier,
        alert_bot_token=token,
        alert_chat_id=_alert_chat_id(env),
        web_password_hash=env.get("WEB_PASSWORD_HASH") or None,
        web_secret_key=env.get("WEB_SECRET_KEY") or None,
        web_https_only=_value(env, "WEB_HTTPS_ONLY", "").lower() in ("1", "true", "yes"),
        web_api_docs=_value(env, "WEB_API_DOCS", "").lower() in ("1", "true", "yes"),
        web_dist=Path(_value(env, "WEB_DIST_DIR", "") or "web/dist"),
        vapid_private_key=_value(env, "VAPID_PRIVATE_KEY", "") or None,
        vapid_public_key=_value(env, "VAPID_PUBLIC_KEY", "") or None,
        vapid_subject=_value(env, "VAPID_SUBJECT", "") or None,
        log_level=_value(env, "LOG_LEVEL", "INFO"),
        retention_days=_retention_days(env),
        images_dir=Path(images_dir) if (images_dir := _value(env, "IMAGES_DIR", "")) else None,
        images_max_mb=_images_max_mb(env),
        backup_s3_endpoint=_value(env, "BACKUP_S3_ENDPOINT", "") or None,
        backup_s3_bucket=_value(env, "BACKUP_S3_BUCKET", "") or None,
        backup_s3_access_key_id=_value(env, "BACKUP_S3_ACCESS_KEY_ID", "") or None,
        backup_s3_secret_access_key=_value(env, "BACKUP_S3_SECRET_ACCESS_KEY", "") or None,
        backup_s3_region=_value(env, "BACKUP_S3_REGION", "auto"),
        backup_prefix=_value(env, "BACKUP_PREFIX", "velkgram/"),
        backup_keep=_backup_keep(env),
        app_timezone=_app_timezone(env),
    )
