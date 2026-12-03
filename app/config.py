# app/config.py
import json
from functools import lru_cache
from pathlib import Path
from typing import Annotated, ClassVar, List, Literal, Optional

from pydantic import Field, SecretStr, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = BASE_DIR / ".env"

class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: ClassVar[str] = "Youtube Automation Backend"
    log_level: ClassVar[str] = "INFO"
    log_sql: ClassVar[bool] = False
    api_v1_prefix: ClassVar[str] = "/api/v1"

    jwt_algorithm: ClassVar[str] = "HS256"
    access_token_expire_minutes: ClassVar[int] = 30
    refresh_token_expire_days: ClassVar[int] = 7

    password_min_length: ClassVar[int] = 8
    otp_length: ClassVar[int] = 6
    password_reset_otp_expire_minutes: ClassVar[int] = 10
    password_reset_otp_max_attempts: ClassVar[int] = 5
    password_reset_otp_resend_cooldown_seconds: ClassVar[int] = 60

    smtp_host: ClassVar[str] = "smtp.gmail.com"
    smtp_port: ClassVar[int] = 587
    smtp_use_tls: ClassVar[bool] = True
    smtp_timeout_seconds: ClassVar[int] = 15
    smtp_from_name: ClassVar[str] = "Youtube Automation"

    storage_region: ClassVar[str] = "auto"
    storage_signed_url_ttl_seconds: ClassVar[int] = 3600
    storage_signed_url_max_ttl_seconds: ClassVar[int] = 7 * 24 * 3600
    storage_request_timeout_seconds: ClassVar[int] = 30
    storage_upload_timeout_seconds: ClassVar[int] = 600
    storage_connect_timeout_seconds: ClassVar[int] = 10
    storage_max_attempts: ClassVar[int] = 3
    storage_max_pool_connections: ClassVar[int] = 64
    storage_multipart_chunk_bytes: ClassVar[int] = 8 * 1024 * 1024
    storage_multipart_concurrency: ClassVar[int] = 4
    storage_multipart_buffered_chunks: ClassVar[int] = 6
    storage_image_max_bytes: ClassVar[int] = 10 * 1024 * 1024
    storage_image_content_types: ClassVar[List[str]] = [
        "image/jpeg",
        "image/png",
        "image/webp",
        "image/gif",
    ]
    storage_max_tags: ClassVar[int] = 20
    storage_max_tag_length: ClassVar[int] = 30
    storage_list_default_limit: ClassVar[int] = 20
    storage_list_max_limit: ClassVar[int] = 100

    media_video_max_bytes: ClassVar[int] = int(1.5 * 1024 * 1024 * 1024)
    media_video_content_types: ClassVar[List[str]] = [
        "video/mp4",
        "video/quicktime",
        "video/x-msvideo",
        "video/x-matroska",
        "video/webm",
        "video/mpeg",
    ]
    media_video_extensions: ClassVar[List[str]] = [
        ".mp4",
        ".m4v",
        ".mov",
        ".avi",
        ".mkv",
        ".webm",
        ".mpeg",
        ".mpg",
    ]
    media_staging_prefix: ClassVar[str] = "staging"
    media_part_size_bytes: ClassVar[int] = 16 * 1024 * 1024
    media_min_part_size_bytes: ClassVar[int] = 5 * 1024 * 1024
    media_max_parts: ClassVar[int] = 10000
    media_part_url_ttl_seconds: ClassVar[int] = 6 * 3600
    media_client_parallel_parts: ClassVar[int] = 4
    media_retention_hours: ClassVar[int] = 24
    media_upload_window_hours: ClassVar[int] = 12
    media_max_active_per_user: ClassVar[int] = 5
    media_max_staged_bytes_total: ClassVar[int] = 8 * 1024 * 1024 * 1024
    media_reaper_interval_seconds: ClassVar[int] = 300
    media_reaper_batch_size: ClassVar[int] = 50
    media_signature_probe_bytes: ClassVar[int] = 32
    media_file_name_max_length: ClassVar[int] = 255

    yt_upload_max_accounts: ClassVar[int] = 50
    # One normal run plus ONE retry per channel. Only temporary problems are retried
    # (network, YouTube 5xx, storage hiccups); reconnect/invalid-details errors fail at once.
    # Inside one run, YouTube chunks are already retried and resumed (yt_upload_chunk_retries).
    yt_upload_max_attempts: ClassVar[int] = 2
    yt_upload_retry_delays_seconds: ClassVar[List[int]] = [30]
    yt_upload_api_url: ClassVar[str] = "https://www.googleapis.com/upload/youtube/v3/videos"
    yt_upload_chunk_bytes: ClassVar[int] = 16 * 1024 * 1024
    yt_upload_chunk_alignment_bytes: ClassVar[int] = 256 * 1024
    yt_upload_chunk_retries: ClassVar[int] = 5
    yt_upload_chunk_backoff_seconds: ClassVar[float] = 2.0
    yt_upload_chunk_backoff_max_seconds: ClassVar[float] = 30.0
    yt_upload_http_timeout_seconds: ClassVar[int] = 300
    yt_upload_concurrency: ClassVar[int] = 10
    yt_upload_daily_limit: ClassVar[int] = 100
    yt_upload_quota_timezone: ClassVar[str] = "America/Los_Angeles"
    yt_upload_worker_enabled: ClassVar[bool] = True
    yt_upload_worker_poll_seconds: ClassVar[int] = 3
    yt_upload_worker_shutdown_seconds: ClassVar[int] = 60
    yt_upload_heartbeat_seconds: ClassVar[int] = 15
    yt_upload_progress_interval_seconds: ClassVar[int] = 3
    yt_upload_stale_after_seconds: ClassVar[int] = 120
    yt_upload_stale_sweep_seconds: ClassVar[int] = 30
    yt_upload_source_url_ttl_seconds: ClassVar[int] = 12 * 3600
    yt_upload_range_timeout_seconds: ClassVar[int] = 60
    yt_upload_range_retries: ClassVar[int] = 4
    yt_upload_error_max_length: ClassVar[int] = 500
    yt_title_max_length: ClassVar[int] = 100
    yt_description_max_bytes: ClassVar[int] = 5000
    yt_tag_max_length: ClassVar[int] = 30
    yt_max_tags: ClassVar[int] = 100
    yt_tags_max_total_chars: ClassVar[int] = 500
    yt_default_category_id: ClassVar[str] = "22"
    yt_default_privacy: ClassVar[str] = "private"
    yt_thumbnail_content_types: ClassVar[List[str]] = ["image/jpeg", "image/png"]
    yt_watch_url_template: ClassVar[str] = "https://www.youtube.com/watch?v={video_id}"
    yt_list_default_limit: ClassVar[int] = 20
    yt_list_max_limit: ClassVar[int] = 100
    yt_account_notes_max_length: ClassVar[int] = 500
    google_userinfo_url: ClassVar[str] = "https://www.googleapis.com/oauth2/v3/userinfo"
    google_userinfo_timeout_seconds: ClassVar[int] = 10
    google_client_id_pattern: ClassVar[str] = r"^[A-Za-z0-9._-]{8,200}\.apps\.googleusercontent\.com$"
    google_client_secret_min_length: ClassVar[int] = 8
    google_client_secret_max_length: ClassVar[int] = 256
    google_scopes: ClassVar[List[str]] = [
        "openid",
        "https://www.googleapis.com/auth/userinfo.email",
        "https://www.googleapis.com/auth/youtube.upload",
        "https://www.googleapis.com/auth/youtube.readonly",
        "https://www.googleapis.com/auth/youtube.force-ssl",
        "https://www.googleapis.com/auth/yt-analytics.readonly",
    ]
    google_required_scopes: ClassVar[List[str]] = [
        "https://www.googleapis.com/auth/youtube.upload",
        "https://www.googleapis.com/auth/youtube.readonly",
        "https://www.googleapis.com/auth/youtube.force-ssl",
        "https://www.googleapis.com/auth/yt-analytics.readonly",
    ]
    yt_analytics_scope: ClassVar[str] = "https://www.googleapis.com/auth/yt-analytics.readonly"
    yt_analytics_max_videos: ClassVar[int] = 2000
    yt_analytics_page_size: ClassVar[int] = 50
    # A channel counts as "not synced for a while" (is_stale, reminder popup) after this.
    yt_analytics_sync_ttl_seconds: ClassVar[int] = 12 * 3600
    # A channel can be synced again only after this (one clock for the channel button and
    # "Sync all"). A FAILED sync may retry after the short failed cooldown.
    yt_analytics_sync_cooldown_seconds: ClassVar[int] = 3 * 3600
    yt_analytics_sync_failed_cooldown_seconds: ClassVar[int] = 300
    yt_analytics_sync_stale_seconds: ClassVar[int] = 900
    yt_analytics_report_ttl_seconds: ClassVar[int] = 3 * 3600
    # Analytics reports only change once a day (YouTube data is 2+ days behind). A Sync
    # does not ask YouTube again for a report that was loaded more recently than this.
    yt_analytics_report_min_refresh_seconds: ClassVar[int] = 20 * 3600
    # A report YouTube failed to build is not asked for again for this long, a Sync
    # included (it keeps showing "unavailable").
    yt_analytics_failure_retry_seconds: ClassVar[int] = 6 * 3600
    # Data API budget (units). A Sync fetches only new + the newest videos; every video is
    # refreshed (and deleted ones removed) at most this often.
    yt_analytics_full_refresh_seconds: ClassVar[int] = 20 * 3600
    yt_analytics_light_recent_videos: ClassVar[int] = 100
    # Reports are served from the database even after the TTL above has passed; only a
    # Sync refreshes them. Rows are deleted this long after they went stale.
    yt_analytics_cache_retention_seconds: ClassVar[int] = 2 * 86400
    # A Sync also loads the reports for these ranges (in this order), so the dashboard
    # opens instantly afterwards. 10 = the number of top videos the dashboard asks for.
    yt_analytics_prewarm_days: ClassVar[list] = [28, 7, 90, 365]
    yt_analytics_prewarm_top_videos_limit: ClassVar[int] = 10
    # The overview reads this many days of snapshots in one query.
    yt_analytics_growth_window_days: ClassVar[int] = 100
    yt_analytics_comments_ttl_seconds: ClassVar[int] = 6 * 3600
    yt_analytics_data_delay_days: ClassVar[int] = 2
    yt_analytics_default_days: ClassVar[int] = 28
    yt_analytics_max_days: ClassVar[int] = 730
    yt_analytics_top_videos_default: ClassVar[int] = 25
    yt_analytics_top_videos_max: ClassVar[int] = 200
    yt_analytics_search_terms_limit: ClassVar[int] = 25
    yt_analytics_country_limit: ClassVar[int] = 25
    yt_analytics_comments_limit: ClassVar[int] = 100
    yt_analytics_min_video_age_days: ClassVar[int] = 7
    yt_analytics_min_videos_for_insights: ClassVar[int] = 10
    yt_analytics_min_slot_videos: ClassVar[int] = 2
    yt_analytics_min_tag_videos: ClassVar[int] = 2
    yt_analytics_min_group_videos: ClassVar[int] = 3
    yt_analytics_neighbor_window_days: ClassVar[int] = 90
    yt_analytics_neighbor_min: ClassVar[int] = 3
    yt_analytics_default_timezone: ClassVar[str] = "Asia/Kolkata"
    yt_analytics_short_max_seconds: ClassVar[int] = 180
    yt_analytics_sync_error_max_length: ClassVar[int] = 300
    yt_analytics_snapshot_retention_days: ClassVar[int] = 800
    gemini_api_base_url: ClassVar[str] = "https://generativelanguage.googleapis.com/v1beta"
    gemini_timeout_seconds: ClassVar[int] = 120
    gemini_temperature: ClassVar[float] = 0.4
    gemini_max_output_tokens: ClassVar[int] = 16384
    gemini_max_attempts: ClassVar[int] = 2
    yt_ai_report_cache_hours: ClassVar[int] = 12
    yt_ai_force_cooldown_seconds: ClassVar[int] = 120
    yt_ai_daily_report_limit: ClassVar[int] = 30
    yt_ai_default_days: ClassVar[int] = 28
    yt_ai_comment_videos: ClassVar[int] = 5
    yt_ai_comments_per_video: ClassVar[int] = 40
    yt_ai_description_max_chars: ClassVar[int] = 1500
    yt_ai_list_default_limit: ClassVar[int] = 20

    # ── Video downloader (stream-through, nothing is stored) ──
    downloader_enabled: ClassVar[bool] = True
    downloader_allowed_hosts: ClassVar[List[str]] = [
        "youtube.com",
        "youtu.be",
        "instagram.com",
    ]
    downloader_cdn_hosts: ClassVar[List[str]] = [
        "googlevideo.com",
        "youtube.com",
        "cdninstagram.com",
        "fbcdn.net",
    ]
    downloader_url_max_length: ClassVar[int] = 2048
    downloader_extract_timeout_seconds: ClassVar[int] = 60
    downloader_extract_concurrency: ClassVar[int] = 2
    downloader_info_cache_seconds: ClassVar[int] = 600
    downloader_info_cache_max_items: ClassVar[int] = 50
    downloader_info_per_minute: ClassVar[int] = 10
    downloader_prepare_per_minute: ClassVar[int] = 10
    downloader_token_ttl_seconds: ClassVar[int] = 300
    # Total downloads streaming at the same time on this server (not per user).
    # Each HD download runs one ffmpeg process, so keep it low on small hosts.
    downloader_max_concurrent_streams: ClassVar[int] = 5
    downloader_stream_idle_seconds: ClassVar[int] = 180
    downloader_max_duration_seconds: ClassVar[int] = 2 * 3600
    downloader_max_filesize_bytes: ClassVar[int] = 1536 * 1024 * 1024
    downloader_chunk_bytes: ClassVar[int] = 10 * 1024 * 1024
    downloader_connect_timeout_seconds: ClassVar[int] = 15
    downloader_read_timeout_seconds: ClassVar[int] = 60
    downloader_max_height: ClassVar[int] = 2160
    downloader_filename_max_length: ClassVar[int] = 120
    downloader_js_runtimes: ClassVar[List[str]] = ["deno", "node"]

    # ── Redis (rate limits now, Celery queue next) ──
    redis_connect_timeout_seconds: ClassVar[float] = 2.0
    redis_socket_timeout_seconds: ClassVar[float] = 2.0
    health_timeout_seconds: ClassVar[float] = 3.0
    redis_max_connections: ClassVar[int] = 50
    redis_health_check_interval_seconds: ClassVar[int] = 30
    redis_key_prefix: ClassVar[str] = "hubbly"
    # After a Redis error the limiter skips Redis for this long instead of retrying
    # (and waiting for a timeout) on every request.
    redis_failure_cooldown_seconds: ClassVar[float] = 10.0

    # ── Rate limits: name -> (max requests, window in seconds) ──
    # "ip" rules count per client address, "user" rules per logged-in user.
    rate_limit_enabled: ClassVar[bool] = True
    rate_limits: ClassVar[dict] = {
        "auth_login": (20, 300),
        "auth_signup": (10, 3600),
        "auth_forgot_password": (5, 900),
        "auth_reset_password": (10, 900),
        "auth_refresh": (60, 300),
        "upload_create": (30, 600),
        "upload_ai_metadata": (20, 600),
        "upload_actions": (60, 300),
        # Safety net only; the real limit is the 3 hour cooldown per channel.
        "analytics_sync": (30, 600),
        "analytics_sync_all": (10, 600),
    }

    # ── Upload execution (Celery) ──
    # Names of the two Celery queues. "uploads" only carries long upload tasks; "default"
    # carries the short dispatcher/maintenance tasks, so they are never stuck behind uploads.
    celery_upload_queue: ClassVar[str] = "uploads"
    celery_default_queue: ClassVar[str] = "default"
    # Analytics syncs (a minute or more each) get their own queue and workers.
    celery_sync_queue: ClassVar[str] = "sync"
    # How often Beat runs the dispatcher (new uploads start within this time at worst;
    # the API also kicks it immediately when an upload becomes ready).
    upload_dispatch_interval_seconds: ClassVar[float] = 5.0
    upload_dispatch_candidate_limit: ClassVar[int] = 500
    # Postgres advisory lock id: only one dispatcher runs at a time, even with 2 Beats.
    upload_dispatch_lock_id: ClassVar[int] = 7_300_001
    # A queued task nobody picked up within this time is dropped (the reaper re-queues it).
    upload_task_expires_seconds: ClassVar[int] = 900
    # Must be larger than the longest upload; Celery redelivers an unacked message after it.
    celery_visibility_timeout_seconds: ClassVar[int] = 8 * 3600
    media_reaper_beat_seconds: ClassVar[int] = 300

    # ── Live upload updates (SSE) ──
    # Longest wait between two database checks when Redis wake-ups work / do not work.
    upload_stream_tick_seconds: ClassVar[float] = 15.0
    upload_stream_fallback_tick_seconds: ClassVar[float] = 2.5
    # Never read the database for one stream more often than this.
    upload_stream_min_interval_seconds: ClassVar[float] = 1.0
    # A comment line is sent at least this often so proxies keep the stream open.
    upload_stream_heartbeat_seconds: ClassVar[float] = 10.0
    # The stream ends after this; the browser reconnects by itself.
    upload_stream_max_seconds: ClassVar[int] = 900
    upload_stream_max_per_user: ClassVar[int] = 5

    # ── Observability ──
    sentry_traces_sample_rate: ClassVar[float] = 0.0
    request_id_header: ClassVar[str] = "X-Request-ID"

    # ── Loaded from .env / environment variables ──────────────
    # Set DB_AUTO_CREATE_TABLES=false in production and use `alembic upgrade head`.
    db_auto_create_tables: bool = True

    # Database connections. EVERY process opens its own: the API (pool + overflow), each
    # running upload task (task pool + overflow) and each short Celery task. The sum over all
    # containers must stay below what the database / pooler allows. See docs/DB_CONNECTIONS.md.
    db_pool_size: int = 5
    db_max_overflow: int = 10
    db_pool_timeout: int = 30
    db_pool_recycle: int = 1800
    db_task_pool_size: int = 2
    db_task_max_overflow: int = 2

    # REDIS_URL=redis://localhost:6379/0   (rediss:// for TLS, e.g. ElastiCache with encryption)
    # Not set = no Redis: limits fall back to per-process memory (fine for local dev only).
    redis_url: Optional[SecretStr] = None

    # How many reverse proxies sit in front of the app (load balancer, CDN...).
    # 0 = trust only the direct connection. Behind one AWS load balancer use 1.
    trusted_proxy_hops: int = 0

    # UPLOAD_EXECUTION_MODE=inprocess  -> the API process uploads itself (default, as before)
    # UPLOAD_EXECUTION_MODE=celery     -> Celery workers upload; needs REDIS_URL
    upload_execution_mode: Literal["inprocess", "celery"] = "inprocess"
    # CELERY_BROKER_URL=redis://...  (empty = use REDIS_URL)
    celery_broker_url: Optional[SecretStr] = None
    # Total uploads that may run at once across ALL workers
    # (= number of upload worker containers x their --concurrency).
    upload_total_slots: int = 20
    # Channels of one video that may upload in parallel (celery mode).
    upload_parallel_per_job: int = 3
    # When the fleet is mostly idle one video may use more channels at once:
    # more than 50% of the slots free -> MID, more than 75% free -> HIGH.
    # Running uploads are never stopped; the lower cap applies again to new starts.
    upload_parallel_per_job_mid: int = 6
    upload_parallel_per_job_high: int = 8
    # Upper bound for one user's slots: max(this, total_slots // active_users).
    # It is NOT a guarantee: with more active users than slots / this value, each
    # user gets total_slots // active_users.
    upload_user_min_slots: int = 4

    # YouTube Data API units one user may spend per (Pacific Time) day on Analytics
    # (Sync, comments). Uploads are counted apart (yt_upload_daily_limit, 100 per user).
    # Google's project-wide default is 10,000 units/day for everybody together.
    yt_data_units_daily_limit: int = 9000

    # SENTRY_DSN=https://...  (empty = Sentry off)
    sentry_dsn: Optional[str] = None
    database_url: SecretStr
    jwt_secret_key: SecretStr

    # GOOGLE_REDIRECT_URI=https://your-backend.com/api/v1/youtube/callback
    google_redirect_uri: str = "http://localhost:8000/api/v1/youtube/callback"

    # FRONTEND_URL=https://your-frontend.com
    frontend_url: str = "http://localhost:3000"

    # CORS_ORIGINS=http://localhost:3000,http://localhost:5173
    # (comma-separated; JSON list '["a","b"]' bhi chalega)
    cors_origins: Annotated[List[str], NoDecode] = [
        "http://localhost:3000",
        "http://localhost:5173",
    ]

    smtp_username: Optional[str] = None
    smtp_password: Optional[SecretStr] = None

    # APP_ENV=production turns off the interactive docs and debug behaviour
    app_env: str = "development"

    # Cloudflare R2 (S3 compatible). R2_ENDPOINT_URL is optional when R2_ACCOUNT_ID is set.
    r2_account_id: Optional[str] = None
    r2_endpoint_url: Optional[str] = None
    r2_bucket_name: Optional[str] = None
    r2_access_key_id: Optional[str] = None
    r2_secret_access_key: Optional[SecretStr] = None

    token_encryption_key: Optional[SecretStr] = None

    # GEMINI_API_KEY=your-google-ai-studio-key
    gemini_api_key: Optional[SecretStr] = None

    # GEMINI_MODEL_FAST / GEMINI_MODEL_DEEP can be changed without touching the code
    gemini_model_fast: str = "gemini-3.5-flash"
    gemini_model_deep: str = "gemini-3.5-flash"

    # Video downloader (all optional).
    # YTDLP_COOKIES_FILE=/etc/secrets/cookies.txt  (Netscape format; helps with Instagram and
    #   with YouTube "confirm you are not a bot" checks)
    # YTDLP_PROXY=http://user:pass@host:port       (residential proxy if YouTube blocks the server IP)
    # FFMPEG_PATH=/usr/bin/ffmpeg                  (otherwise ffmpeg on PATH or imageio-ffmpeg is used)
    ytdlp_cookies_file: Optional[str] = None
    ytdlp_proxy: Optional[str] = None
    ffmpeg_path: Optional[str] = None

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value):
        if value is None:
            return []
        if isinstance(value, str):
            raw = value.strip()
            if not raw:
                return []
            if raw.startswith("["):
                try:
                    parsed = json.loads(raw)
                except json.JSONDecodeError as exc:
                    raise ValueError("CORS_ORIGINS looks like JSON but is invalid") from exc
                return [str(item).strip().rstrip("/") for item in parsed if str(item).strip()]
            return [item.strip().rstrip("/") for item in raw.split(",") if item.strip()]
        if isinstance(value, (list, tuple, set)):
            return [str(item).strip().rstrip("/") for item in value if str(item).strip()]
        return value

    @field_validator("frontend_url")
    @classmethod
    def normalize_frontend_url(cls, value: str) -> str:
        return value.strip().rstrip("/")

    @field_validator("database_url")
    @classmethod
    def normalize_database_url(cls, value: SecretStr) -> SecretStr:
        raw = value.get_secret_value().strip()
        if raw.startswith("postgres://"):
            raw = "postgresql+asyncpg://" + raw[len("postgres://"):]
        elif raw.startswith("postgresql://"):
            raw = "postgresql+asyncpg://" + raw[len("postgresql://"):]
        allowed_prefixes = ("postgresql+asyncpg://", "sqlite+aiosqlite://")
        if not raw.startswith(allowed_prefixes):
            raise ValueError(
                "DATABASE_URL must be a PostgreSQL connection string, "
                "e.g. postgresql://user:password@host:5432/postgres"
            )
        return SecretStr(raw)

    @field_validator("redis_url")
    @classmethod
    def validate_redis_url(cls, value: Optional[SecretStr]) -> Optional[SecretStr]:
        if value is None:
            return None
        raw = value.get_secret_value().strip()
        if not raw:
            return None
        if not raw.startswith(("redis://", "rediss://")):
            raise ValueError("REDIS_URL must start with redis:// or rediss://")
        return SecretStr(raw)

    @field_validator("celery_broker_url")
    @classmethod
    def validate_celery_broker_url(cls, value: Optional[SecretStr]) -> Optional[SecretStr]:
        if value is None:
            return None
        raw = value.get_secret_value().strip()
        if not raw:
            return None
        if not raw.startswith(("redis://", "rediss://")):
            raise ValueError("CELERY_BROKER_URL must start with redis:// or rediss://")
        return SecretStr(raw)

    @field_validator(
        "upload_total_slots",
        "upload_parallel_per_job",
        "upload_parallel_per_job_mid",
        "upload_parallel_per_job_high",
        "upload_user_min_slots",
    )
    @classmethod
    def validate_positive_slots(cls, value: int) -> int:
        if value < 1 or value > 1000:
            raise ValueError("upload slot settings must be between 1 and 1000")
        return value

    @field_validator("yt_data_units_daily_limit")
    @classmethod
    def validate_data_units(cls, value: int) -> int:
        if value < 0 or value > 1_000_000:
            raise ValueError("YouTube data unit settings must be between 0 and 1000000")
        return value

    @field_validator("trusted_proxy_hops")
    @classmethod
    def validate_trusted_proxy_hops(cls, value: int) -> int:
        if value < 0 or value > 5:
            raise ValueError("TRUSTED_PROXY_HOPS must be between 0 and 5")
        return value

    @field_validator("jwt_secret_key")
    @classmethod
    def validate_jwt_secret(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value()) < 32:
            raise ValueError("JWT_SECRET_KEY must be at least 32 characters long")
        return value

    @field_validator("smtp_password")
    @classmethod
    def strip_smtp_password_spaces(cls, value: Optional[SecretStr]) -> Optional[SecretStr]:
        if value is None:
            return value
        return SecretStr(value.get_secret_value().replace(" ", ""))

    @model_validator(mode="after")
    def celery_mode_needs_a_broker(self) -> "Settings":
        if self.upload_execution_mode == "celery" and self.celery_broker is None:
            raise ValueError(
                "UPLOAD_EXECUTION_MODE=celery needs REDIS_URL (or CELERY_BROKER_URL) to be set"
            )
        return self

    @property
    def redis_configured(self) -> bool:
        return self.redis_url is not None

    @property
    def celery_mode(self) -> bool:
        return self.upload_execution_mode == "celery"

    @property
    def inprocess_worker_enabled(self) -> bool:
        """The old in-API worker runs only in inprocess mode."""
        return self.yt_upload_worker_enabled and not self.celery_mode

    @property
    def celery_broker(self) -> Optional[str]:
        source = self.celery_broker_url or self.redis_url
        return source.get_secret_value() if source is not None else None

    @property
    def is_production(self) -> bool:
        return self.app_env.strip().lower() == "production"

    @property
    def debug(self) -> bool:
        return not self.is_production

    @property
    def r2_endpoint(self) -> Optional[str]:
        explicit = (self.r2_endpoint_url or "").strip().rstrip("/")
        if explicit:
            return explicit
        account = (self.r2_account_id or "").strip()
        return f"https://{account}.r2.cloudflarestorage.com" if account else None

    @property
    def r2_configured(self) -> bool:
        return bool(
            self.r2_endpoint
            and (self.r2_bucket_name or "").strip()
            and (self.r2_access_key_id or "").strip()
            and self.r2_secret_access_key
            and self.r2_secret_access_key.get_secret_value().strip()
        )

    @property
    def media_part_count_limit(self) -> int:
        return self.media_max_parts

    @property
    def smtp_from_email(self) -> Optional[str]:
        return self.smtp_username

    @property
    def gemini_configured(self) -> bool:
        return bool(self.gemini_api_key and self.gemini_api_key.get_secret_value().strip())

    @property
    def smtp_configured(self) -> bool:
        return bool(
            self.smtp_username
            and self.smtp_password
            and self.smtp_password.get_secret_value()
        )

def _check_fixed_values() -> None:
    problems = []
    if Settings.yt_upload_chunk_bytes % Settings.yt_upload_chunk_alignment_bytes:
        problems.append("yt_upload_chunk_bytes must be a multiple of 256 KiB")
    if Settings.media_part_size_bytes < Settings.media_min_part_size_bytes:
        problems.append("media_part_size_bytes must be at least media_min_part_size_bytes")
    if Settings.media_video_max_bytes > Settings.media_part_size_bytes * Settings.media_max_parts:
        problems.append("media_video_max_bytes does not fit in media_max_parts parts")
    if len(Settings.yt_upload_retry_delays_seconds) < 1:
        problems.append("yt_upload_retry_delays_seconds cannot be empty")
    if Settings.yt_upload_max_attempts < 1:
        problems.append("yt_upload_max_attempts must be at least 1")
    if problems:
        raise RuntimeError("Invalid fixed settings: " + "; ".join(problems))


@lru_cache
def get_settings() -> Settings:
    _check_fixed_values()
    try:
        return Settings()
    except ValidationError as exc:
        problems = []
        for error in exc.errors():
            location = ".".join(str(part) for part in error["loc"]).upper() or "SETTINGS"
            problems.append(f"{location}: {error['msg']}")
        raise RuntimeError(
            "Environment configuration is invalid or incomplete. "
            "Please fix your .env file and restart the application. "
            "Details: " + " | ".join(problems)
        ) from exc

settings = get_settings()