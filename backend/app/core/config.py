"""
Centralized application configuration.

All secrets/config are loaded from environment variables (via a `.env` file
in local dev). Nothing here should ever be hardcoded with real secrets -
`.env.example` documents what's required and `.env` (gitignored) holds the
real values.
"""
from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # --- App ---
    APP_NAME: str = "Volta Auth Service"
    ENVIRONMENT: str = "development"
    DEBUG: bool = True

    # --- Database ---
    # Async SQLAlchemy needs the "postgresql+asyncpg://" driver prefix.
    # Keep this URL WITHOUT any "?ssl=..." query param - asyncpg doesn't parse
    # that the way psycopg2 does. SSL is controlled separately via
    # DB_SSL_REQUIRED so switching Neon <-> local Postgres is a one-flag change.
    DATABASE_URL: str = (
        "postgresql+asyncpg://volta_user:volta_password@localhost:5432/volta_auth"
    )
    # True for hosted Postgres that requires TLS (Neon, Supabase, RDS, ...).
    # False for a local/self-hosted Postgres with no TLS configured.
    DB_SSL_REQUIRED: bool = False

    # --- JWT ---
    # HS256 chosen over RS256 for this service - see README "Security trade-offs".
    JWT_SECRET_KEY: str = "change-this-secret-in-env"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    # Clock-skew tolerance when validating token times. Servers (and WSL/VM clocks) drift by a
    # fraction of a second to a few seconds, and a token must not be rejected as "issued in the
    # future" because the validating clock is slightly behind the issuing one.
    JWT_LEEWAY_SECONDS: int = 10
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    # A refresh token that was just rotated may be presented again for this long without counting as theft, as long as the
    # token it was rotated into is still active (a reload cut the response off, two tabs raced). 0 turns the grace off.
    REFRESH_TOKEN_REUSE_GRACE_SECONDS: int = 30
    # Browser sessions (`X-Auth-Transport: cookie`) keep the refresh token in this httpOnly cookie.
    # The path must match the browser-visible path of /auth (e.g. "/api/auth" behind the /api gateway or dev proxy).
    AUTH_COOKIE_NAME: str = "volta_rt"
    AUTH_COOKIE_PATH: str = "/auth"
    AUTH_COOKIE_SECURE: bool = True
    AUTH_COOKIE_SAMESITE: str = "strict"
    PASSWORD_RESET_TOKEN_EXPIRE_MINUTES: int = 30

    # --- CORS ---
    # Explicit allow-list, never "*", because we allow credentials (cookies/auth headers).
    CORS_ORIGINS: list[str] = [
        "http://localhost:3000",
        "http://localhost:5173",
        "http://127.0.0.1:8000",
        "http://localhost:8000",
        "http://127.0.0.1:8765",
        "http://localhost:8765",
    ]

    # --- Google OAuth ---
    GOOGLE_CLIENT_ID: str = ""
    GOOGLE_CLIENT_SECRET: str = ""
    GOOGLE_REDIRECT_URI: str = "http://localhost:8000/auth/google/callback"

    # --- Rate limiting ---
    # Empty keeps counters in this process (fine for one replica, wrong for several).
    # Set a Redis URL (use a database index other than the live-data one) to share counters.
    RATE_LIMIT_STORAGE_URI: str = ""
    RATE_LIMIT_LOGIN: str = "5/minute"
    RATE_LIMIT_PASSWORD_RESET: str = "3/minute"
    RATE_LIMIT_INGEST: str = "120/minute"

    # --- Telemetry ingest (HTTP path = tests/dev only). Not a user JWT. ---
    # Fail closed in production if this is still the development default.
    INGEST_TOKEN: str = "dev-ingest-token"
    INGEST_HTTP_ENABLED: bool = True
    ENERGY_HISTORY_MAX_READINGS: int = 2880
    ENERGY_BALANCE_TOLERANCE_KW: float = 0.05
    # Default DISCOM-style rates used when onboarding omits numeric tariff.
    # Assistant savings and profile.tariff_rate read stored grid_configs first.
    DEFAULT_ENERGY_CHARGE_INR_PER_KWH: float = 8.50
    DEFAULT_EXPORT_CREDIT_INR_PER_KWH: float = 6.20
    # Non-critical appliances at or above this nameplate are "important".
    DEVICE_IMPORTANT_POWER_KW: float = 1.50

    # TimescaleDB holds telemetry history. Separate from DATABASE_URL (auth/onboarding).
    TIMESCALE_DATABASE_URL: str = (
        "postgresql+asyncpg://volta:volta@localhost:5433/volta_ts"
    )
    TIMESCALE_SSL_REQUIRED: bool = False
    TIMESCALE_COMPRESS_AFTER_DAYS: int = 7
    TIMESCALE_RETENTION_DAYS: int = 90
    # Server-side bounds, so a client that vanishes mid-transaction (a write cancelled by its timeout during a
    # network or host stall) can never hold row locks for hours and stall ingest and the schema DDL behind it.
    # The server ends any session left idle inside a transaction this long (0 disables).
    TIMESCALE_IDLE_IN_TRANSACTION_TIMEOUT_SECONDS: int = 60
    # How often the server checks that the client is still connected while a statement runs or waits on a lock
    # (0 disables). Without it a backend whose client is gone waits on a lock for as long as the lock is held.
    TIMESCALE_CLIENT_CONNECTION_CHECK_SECONDS: int = 10
    # A telemetry write transaction is aborted BY THE SERVER after this long (0 disables). Keep it below
    # INGEST_WRITE_TIMEOUT_SECONDS so a blocked write fails cleanly server-side before the client gives up on it.
    TIMESCALE_WRITE_STATEMENT_TIMEOUT_SECONDS: float = 20.0
    # Schema DDL at boot (ensure_schema) waits at most this long for a table lock, then logs and skips the step.
    TIMESCALE_DDL_LOCK_TIMEOUT_SECONDS: float = 5.0
    # The API gives connect + ensure_schema this long at startup. Outside production it then starts without
    # telemetry history; in production it fails fast with a clear error.
    TIMESCALE_STARTUP_TIMEOUT_SECONDS: float = 30.0

    # Redis holds the latest snapshot + pub/sub for WebSocket fan-out.
    REDIS_URL: str = "redis://localhost:6379/0"
    REDIS_KEY_PREFIX: str = "volta:live:"
    REDIS_LIVE_TTL_SECONDS: int = 120
    NOTIFICATION_KEY_PREFIX: str = "volta:notify:"
    NOTIFICATION_CACHE_TTL_SECONDS: int = 30

    # RabbitMQ: simulator publishes, backend worker consumes.
    RABBITMQ_URL: str = "amqp://volta:volta@localhost:5672/volta"
    RABBITMQ_EXCHANGE: str = "telemetry"
    RABBITMQ_EXCHANGE_TYPE: str = "topic"
    RABBITMQ_ROUTING_KEY: str = "telemetry.ingest"
    RABBITMQ_QUEUE: str = "telemetry.ingest"
    RABBITMQ_PREFETCH: int = 50
    RABBITMQ_DLX: str = "telemetry.dlx"
    RABBITMQ_DLQ: str = "telemetry.ingest.dead"
    # The automation worker reads its own copy of every tick from this queue. Stale ticks are useless to it, so the
    # queue forgets them: a message lives at most RABBITMQ_AUTOMATION_TTL_MS and the queue holds at most
    # RABBITMQ_AUTOMATION_MAX_LENGTH (oldest dropped first), so a stopped worker cannot make the broker grow.
    RABBITMQ_AUTOMATION_QUEUE: str = "telemetry.automation"
    RABBITMQ_AUTOMATION_TTL_MS: int = 60_000
    RABBITMQ_AUTOMATION_MAX_LENGTH: int = 5_000

    # --- Ingest worker: competing consumers and batched Timescale writes ---
    # Run any number of ingest-worker replicas on the one queue. Each replica buffers valid ticks and
    # writes them in one transaction, then acks. A flush happens at INGEST_BATCH_SIZE ticks or when the
    # oldest buffered tick is INGEST_BATCH_MAX_AGE_SECONDS old, whichever comes first. Nothing is acked
    # before its batch is committed. 1 = one tick per transaction (the pre-Phase-5 behaviour).
    # Clamped to RABBITMQ_PREFETCH: the broker never delivers more unacked ticks than that, so a larger
    # batch could only ever flush on age. Keep PREFETCH >= 2 x BATCH_SIZE so reading overlaps writing.
    INGEST_BATCH_SIZE: int = 25
    INGEST_BATCH_MAX_AGE_SECONDS: float = 0.5
    # One batch write may take this long before it counts as a transient failure and is requeued.
    INGEST_WRITE_TIMEOUT_SECONDS: float = 30.0
    # A tick whose own write keeps failing for a non-transient reason is dead-lettered after this many
    # failed writes (counted per replica, and from x-delivery-count when the queue is a quorum queue).
    INGEST_MAX_ATTEMPTS: int = 5
    # Pause before a whole batch is requeued after a transient failure (database down): doubles up to the max.
    INGEST_RETRY_BACKOFF_SECONDS: float = 1.0
    INGEST_RETRY_BACKOFF_MAX_SECONDS: float = 30.0
    # SIGTERM: stop consuming, then flush what is buffered for at most this long. Keep it below the
    # orchestrator's termination grace period (Kubernetes default 30 s).
    INGEST_SHUTDOWN_TIMEOUT_SECONDS: float = 25.0
    # How often each replica publishes the queue depth gauges. 0 turns the poller off.
    INGEST_LAG_POLL_SECONDS: float = 5.0

    # Dashboard live feed (FastAPI WebSocket). Auth is the user JWT.
    WS_PATH: str = "/ws/energy"
    WS_HEARTBEAT_SECONDS: int = 30
    # False in pytest so HTTP tests stay on the in-memory store.
    TELEMETRY_IO_ENABLED: bool = True

    # --- Frontend (used to redirect after OAuth completes) ---
    FRONTEND_URL: str = "http://localhost:3000"

    # Comma-separated emails that may upload shared manuals and policies.
    # A user with is_admin=true is also an admin. Empty means flag-only.
    SURYAA_ADMIN_EMAILS: str = ""

    # Original uploads. Embeddings live in Postgres; this directory holds the file.
    KNOWLEDGE_STORAGE_DIR: str = "var/knowledge"
    KNOWLEDGE_MAX_UPLOAD_BYTES: int = 15 * 1024 * 1024
    KNOWLEDGE_USE_PGVECTOR: bool = True
    RATE_LIMIT_KNOWLEDGE: str = "30/minute"

    # Device commands stay off until both flags allow them.
    # KILL_SWITCH true means every command is rejected.
    DEVICE_CONTROL_ENABLED: bool = False
    DEVICE_KILL_SWITCH: bool = True
    # How long a proposed action may wait for the user's confirmation.
    ACTION_CONFIRMATION_TTL_SECONDS: int = 120
    # Finished or expired proposals keep their LangGraph checkpoint this long before pruning.
    ACTION_CHECKPOINT_RETENTION_HOURS: int = 24
    DEVICE_COMMAND_EXCHANGE: str = "device.commands"
    DEVICE_COMMAND_QUEUE: str = "device.commands"
    DEVICE_COMMAND_SIMULATOR_QUEUE: str = "simulator.device.commands"
    DEVICE_COMMAND_ROUTING_KEY: str = "device.command"
    # Transactional outbox: a confirmed command is recorded with the request's own transaction and published after the
    # commit by the relay (tracker 4.3, 4.5). False publishes inside the request, as before Phase 4.
    DEVICE_COMMAND_OUTBOX_ENABLED: bool = True
    OUTBOX_POLL_SECONDS: float = 2.0
    OUTBOX_BATCH_SIZE: int = 20
    OUTBOX_MAX_ATTEMPTS: int = 5
    OUTBOX_BACKOFF_SECONDS: float = 2.0
    # A command older than this when the relay finally reaches it is dropped: switching a heater on because of a
    # confirmation given ten minutes ago, after an outage, is not what the user asked for.
    DEVICE_COMMAND_MAX_AGE_SECONDS: int = 300
    # Where a queued command's outcome comes from (docs/ARCHITECTURE.md §4.4).
    #   device:  the device (the simulator) acknowledges each command on DEVICE_RESULT_ROUTING_KEY with what it did, and
    #            device-worker records that. A command sent but not acknowledged within DEVICE_COMMAND_ACK_TIMEOUT_SECONDS
    #            fails with "no confirmation from the device" (device-worker sweeps every DEVICE_COMMAND_ACK_SWEEP_SECONDS).
    #   virtual: no device answers; device-worker decides from a static rule. Only for setups with no simulator.
    DEVICE_COMMAND_RESULT_MODE: Literal["device", "virtual"] = "device"
    DEVICE_RESULT_QUEUE: str = "device.results"
    DEVICE_RESULT_ROUTING_KEY: str = "device.result"
    DEVICE_COMMAND_ACK_TIMEOUT_SECONDS: int = 30
    DEVICE_COMMAND_ACK_SWEEP_SECONDS: float = 5.0

    # --- Email (docs/multi-agent/22-email.md) ---
    # Every email the product sends goes through one queue and one worker (`app.modules.mail`): password reset, welcome and
    # address verification, critical alerts, a rule's "email me" action and the weekly and monthly report.
    # Celery broker defaults to RABBITMQ_URL. Queue: suryaa.notifications.
    CELERY_BROKER_URL: str = ""
    # "resend", "sendgrid" or "console" (development only: prints the message, links included, to the worker log).
    # Empty picks whichever provider has a key; with no key, email is off and nothing is queued.
    EMAIL_PROVIDER: str = ""
    RESEND_API_KEY: str = ""
    SENDGRID_API_KEY: str = ""
    # The sender must belong to a domain verified with the provider (SPF and DKIM), or the provider rejects the message.
    EMAIL_FROM: str = "Suryaa <alerts@localhost>"
    EMAIL_REPLY_TO: str = ""
    EMAIL_BRAND_NAME: str = "Suryaa"
    EMAIL_TIMEOUT_SECONDS: float = 10.0
    EMAIL_MAX_RETRIES: int = 3
    EMAIL_RETRY_BASE_SECONDS: int = 30
    # Links in emails. The frontend owns the pages; the API owns the one-click unsubscribe endpoint.
    API_PUBLIC_URL: str = "http://localhost:8000"
    PASSWORD_RESET_URL_PATH: str = "/reset-password"
    EMAIL_VERIFY_URL_PATH: str = "/verify-email"
    EMAIL_VERIFICATION_TOKEN_EXPIRE_HOURS: int = 48
    EMAIL_SEND_WELCOME: bool = True
    # Global switch for emailing the weekly and monthly report; a user can still opt out for themselves.
    EMAIL_REPORTS_ENABLED: bool = True
    RATE_LIMIT_EMAIL_VERIFICATION: str = "3/minute"

    # --- Help and support (public contact form, app/modules/support) ---
    # Where new contact-form requests are emailed. Empty: requests are still stored, but nobody is emailed about them.
    SUPPORT_INBOX_EMAIL: str = ""
    # Shown to the sender in the acknowledgement email ("We usually reply ...").
    SUPPORT_REPLY_TIME: str = "within one business day"
    # Per client IP (or per user when signed in).
    RATE_LIMIT_CONTACT: str = "5/hour"

    # --- Observability ---
    LOG_LEVEL: str = "INFO"
    # One JSON object per line (for log shippers). Plain text is easier to read locally.
    LOG_JSON: bool = False
    # Traces are exported over OTLP/HTTP. Off by default; the request-id and log
    # correlation below work without it.
    OTEL_ENABLED: bool = False
    OTEL_EXPORTER_OTLP_ENDPOINT: str = ""  # e.g. http://otel-collector:4318
    OTEL_TRACES_SAMPLER_RATIO: float = 1.0
    # Prometheus. /metrics is unauthenticated: expose it on an internal network only.
    METRICS_ENABLED: bool = False
    # Workers have no HTTP server; a port above 0 starts a metrics endpoint for them.
    WORKER_METRICS_PORT: int = 0

    # --- Process model (Phase 5) ---
    # uvicorn worker processes per API pod (read by `python -m app.serve`). More than 1 needs every
    # piece of shared state to live outside the process: see app/core/startup_guards.py.
    WEB_CONCURRENCY: int = 1
    # In-flight requests get this long to finish after SIGTERM before the worker is stopped.
    # Keep it below the orchestrator's termination grace period.
    API_GRACEFUL_SHUTDOWN_SECONDS: int = 20


@lru_cache
def get_settings() -> Settings:
    """Cached settings instance - env is read once per process."""
    return Settings()


settings = get_settings()
