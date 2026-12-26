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
    # Real inverter connectors poll every 5-15 min, so their latest reading is normally minutes old. A non-simulator
    # reading counts as stale only after 2x this (see `assistant/domain/freshness.stale_threshold_seconds`).
    CONNECTOR_STALE_AFTER_SECONDS: int = 1800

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
    # OCR for bill photos (JPG/PNG/WebP) and scanned PDF pages. "local" = Tesseract in this container: bills hold
    # personal data, so the default never sends them to a third party. A managed provider (Azure Document
    # Intelligence, AWS Textract) would be another adapter behind the same port (app/modules/knowledge/extraction).
    KNOWLEDGE_OCR_ENABLED: bool = True
    KNOWLEDGE_OCR_PROVIDER: Literal["local"] = "local"
    KNOWLEDGE_OCR_LANGUAGES: str = "eng+hin+mar"  # MSEDCL bills are bilingual
    KNOWLEDGE_OCR_TIMEOUT_SECONDS: int = 60  # per page
    KNOWLEDGE_OCR_TOTAL_TIMEOUT_SECONDS: int = 180  # per document
    KNOWLEDGE_OCR_MAX_PAGES: int = 20  # scanned (no text layer) pages read per PDF
    KNOWLEDGE_OCR_MIN_CONFIDENCE: float = 60.0  # mean word confidence below this marks the document "low" quality
    KNOWLEDGE_OCR_MAX_PIXELS: int = 40_000_000  # decompression-bomb guard for photos
    KNOWLEDGE_OCR_MAX_CONCURRENCY: int = 2  # OCR jobs per API process (CPU bound)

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
    # "resend", "sendgrid" or "console" (development only: logs the message to the worker log, link tokens redacted).
    # Empty picks whichever provider has a key; with no key, email is off and nothing is queued.
    EMAIL_PROVIDER: str = ""
    # Console provider only: log reset/verification links with their token. Off by default (tokens are redacted); the
    # API refuses to start with it on in production and the console provider is never used there.
    EMAIL_CONSOLE_SHOW_LINKS: bool = False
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

    # --- MCP server (app/mcp_server, docs/multi-agent/23-mcp-server.md) ---
    # External AI agents (Claude Desktop, an installer's agent, any MCP client) read this home's energy data and documents
    # and may PROPOSE a device action. They can never confirm one: confirmation happens only in the Volta app.
    # Off by default: when false, /mcp and /integrations/mcp/* are not mounted at all.
    MCP_ENABLED: bool = False
    # The public URL of the MCP endpoint (the OAuth "resource" a token is issued for) and of the token issuer.
    MCP_PUBLIC_URL: str = "http://localhost:8000/mcp"
    MCP_ISSUER_URL: str = "http://localhost:8000"
    # MCP tokens are separate JWTs (type "mcp", this audience), bound to one home and a set of scopes, so a normal login
    # token is never accepted by /mcp and an MCP token is never accepted by the REST API.
    MCP_TOKEN_AUDIENCE: str = "volta-mcp"
    MCP_TOKEN_TTL_MINUTES: int = 60
    MCP_TOKEN_MAX_TTL_MINUTES: int = 1440
    RATE_LIMIT_MCP_TOKENS: str = "10/minute"
    # Where the provenance ledger, the token deny-list and the per-client rate limit live. "memory" is per process
    # (one replica only); "redis" uses AI_REDIS_URL or REDIS_URL.
    MCP_STORE: Literal["memory", "redis"] = "redis"
    # Provenance ledger: what untrusted text (documents) each MCP conversation was given, and for how long it is kept.
    MCP_LEDGER_CONTEXT_TTL_SECONDS: int = 3600
    # Safety net for clients that change or omit their context id: untrusted reads by the same client in this window
    # count for every action it requests.
    MCP_PRINCIPAL_WINDOW_SECONDS: int = 900
    MCP_LEDGER_MAX_EXCERPTS: int = 50
    MCP_EXCERPT_MAX_CHARS: int = 600
    MCP_RATE_LIMIT_PER_MINUTE: int = 60
    # Provenance gate (app/mcp_server/gate.py). See the module docstring for the rules.
    # 0.7, not the guard grey score 0.4: risk_of gives any "System:" label 0.6, which blocked an honest spec sheet in the
    # gate eval; at 0.7 the eval has 0 wrongly blocked and still 0 attacks through (the AI-addressed markers catch them).
    MCP_GATE_INJECTION_SCORE: float = 0.7
    MCP_GATE_ECHO_THRESHOLD: float = 0.6
    MCP_GATE_MIN_ECHO_TOKENS: int = 5
    # When the gate blocks an action because a document told an AI to do it, withhold that chunk from retrieval. Only
    # the user's own private documents are changed; a shared (reviewed) document is logged for an admin instead.
    MCP_QUARANTINE_ON_BLOCK: bool = True
    # Extra Host header values accepted by /mcp (DNS-rebinding protection). The host of MCP_PUBLIC_URL, localhost and
    # 127.0.0.1 are always accepted.
    MCP_ALLOWED_HOSTS: list[str] = []
    # OAuth 2.1 authorization server for MCP clients (app/mcp_server/oauth): dynamic client registration, a consent page
    # in the Volta app ({FRONTEND_URL}/oauth/consent), short access tokens and rotating refresh tokens. Only mounted
    # when MCP_ENABLED is also true. Hand-minted developer tokens (POST /integrations/mcp/tokens) keep working.
    MCP_OAUTH_ENABLED: bool = True
    MCP_ACCESS_TOKEN_TTL_SECONDS: int = 900
    # Sliding: every refresh issues a new refresh token valid this long; an unused connection lapses after it.
    MCP_REFRESH_TOKEN_TTL_DAYS: int = 30
    MCP_AUTH_CODE_TTL_SECONDS: int = 60
    # How long the user has to approve or deny on the consent page.
    MCP_AUTH_REQUEST_TTL_SECONDS: int = 600
    # Registered clients with no live connection and unused this long are deleted by the OAuth maintenance sweep.
    MCP_OAUTH_CLIENT_IDLE_DAYS: int = 30
    # Per client IP and endpoint, for /register, /token and /authorize.
    RATE_LIMIT_MCP_OAUTH: str = "20/minute"
    # Tool-call audit (mcp_tool_calls, app/mcp_server/audit.py): rows older than this are deleted by the platform maintenance
    # sweep (python -m app.agents_platform.maintenance).
    MCP_AUDIT_RETENTION_DAYS: int = 90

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

    # --- Real inverter connectors (app/connectors, worker: python -m app.workers.connectors) ---
    # urlsafe-base64 32-byte AES-GCM key that seals vendor credentials at rest. Generate one with
    #   python -c "from app.connectors.secrets import generate_key; print(generate_key())"
    # Empty: development derives a key from JWT_SECRET_KEY (with a warning); production refuses to start.
    # Rotating it makes every stored credential unreadable: users must reconnect.
    CONNECTOR_SECRET_KEY: str = ""
    # How often the worker looks for connections that are due. Each connection keeps its own poll interval.
    CONNECTOR_POLL_TICK_SECONDS: float = 5.0
    # Vendor calls in flight at once per worker replica.
    CONNECTOR_MAX_CONCURRENCY: int = 8
    # Off: the worker idles and the webhook endpoint answers 404. The connection API still works.
    CONNECTORS_ENABLED: bool = True
    # Fronius is polled on an address the user types. Off: private (LAN) addresses are refused, so a user cannot point
    # the backend at its own network. On only when the backend itself runs on the customer's LAN (self-hosted).
    CONNECTOR_ALLOW_PRIVATE_HOSTS: bool = False
    # Pushes accepted per webhook token (the per-IP RATE_LIMIT_INGEST applies as well). Keyed by a short hash of the
    # token, never the token itself.
    CONNECTOR_WEBHOOK_RATE_LIMIT: str = "60/minute"
    # Saving a connection looks up the home's IANA timezone from its onboarding location (Open-Meteo geocoding, no
    # key). Empty URL: no lookup, the home uses CONNECTOR_DEFAULT_TIMEZONE. The lookup never blocks a save: on a
    # timeout or failure the default is stored.
    CONNECTOR_GEOCODING_URL: str = "https://geocoding-api.open-meteo.com/v1/search"
    CONNECTOR_GEOCODING_TIMEOUT_SECONDS: float = 3.0
    CONNECTOR_DEFAULT_TIMEZONE: str = "Asia/Kolkata"
    # How often the worker refreshes the volta_connector_connections gauge (one GROUP BY query).
    CONNECTOR_GAUGE_REFRESH_SECONDS: float = 60.0


@lru_cache
def get_settings() -> Settings:
    """Cached settings instance - env is read once per process."""
    return Settings()


settings = get_settings()
