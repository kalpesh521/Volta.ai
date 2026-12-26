"""
AI configuration, loaded from the same `.env` as `app.core.config`.

Kept separate from the core Settings so the AI surface (providers, models,
budgets, keys) is reviewed and rotated as one unit. Provider API keys use the
vendors' standard env names so LangSmith / SDK tooling recognises them.
"""
from __future__ import annotations

from enum import StrEnum
from functools import lru_cache
from typing import Literal

from pydantic import BaseModel, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class LLMRole(StrEnum):
    """Which job a model is used for. Each role may use a different model."""

    ROUTER = "router"
    ANSWER = "answer"
    GUARD = "guard"  # grey-zone input classifier (Phase 2). Off unless AI_GUARD_CLASSIFIER_ENABLED.
    JUDGE = "judge"  # L3 answer-quality judge (Phase 3). Offline evals only; never on the request path.


class ModelTarget(BaseModel):
    provider: str
    model: str


class AISettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    AI_ENABLED: bool = True

    # Answer model (quality). Default is the cheapest widely available tier.
    AI_LLM_PROVIDER: str = "google_genai"
    AI_LLM_MODEL: str = "gemini-3.5-flash-lite"
    # Router model (intent classification for ambiguous questions). Empty = answer model.
    AI_ROUTER_LLM_PROVIDER: str = ""
    AI_ROUTER_LLM_MODEL: str = ""
    # Used when the primary provider errors or times out. Empty = no fallback.
    AI_FALLBACK_LLM_PROVIDER: str = ""
    AI_FALLBACK_LLM_MODEL: str = ""
    # Guard model (grey-zone injection classifier). Empty = router model, then answer model.
    AI_GUARD_LLM_PROVIDER: str = ""
    AI_GUARD_LLM_MODEL: str = ""

    # Judge model (offline answer-quality evals, doc 05 §5). Should be a stronger model than the one it judges, so the
    # eval refuses to run until this is set. Empty provider = the answer provider.
    AI_JUDGE_LLM_PROVIDER: str = ""
    AI_JUDGE_LLM_MODEL: str = ""

    AI_LLM_TEMPERATURE: float = 0.1
    AI_LLM_MAX_OUTPUT_TOKENS: int = 800
    AI_LLM_TIMEOUT_SECONDS: float = 20.0
    AI_LLM_MAX_RETRIES: int = 2
    # How structured output is requested from every provider. Empty = the provider's pinned method (`llm/providers.py`).
    # Set it when a routed model rejects the default, for example `function_calling` for an OpenRouter model without
    # JSON-schema support. A method the provider's adapter does not accept stops startup of the first call, not a request.
    AI_LLM_STRUCTURED_OUTPUT_METHOD: Literal["", "function_calling", "json_schema", "json_mode"] = ""

    # --- Model routing (doc 20). Empty AI_ROUTING_TIERS = off: every call uses its role's model exactly as above. ---
    # JSON: {"fast": ["provider:model", ...], "standard": [...], "strong": [...]}. Options within a tier are equivalent
    # (ordered cheapest first when every one has a price in AI_LLM_PRICES_USD_PER_MILLION). A tier left out means "the
    # role's own model". Router and guard calls use fast; a simple answer standard; multi-agent, planning and
    # regenerated answers strong. Validated at startup: an unknown tier or provider stops the process.
    AI_ROUTING_TIERS: str = ""
    # Plans (comma-separated) whose answers may use the strong tier; any other plan is capped at standard.
    AI_ROUTING_STRONG_PLANS: str = "plus"
    # When less than this share of the user's daily (or the tenant's monthly) budget is left, every call uses fast.
    AI_ROUTING_LOW_BUDGET_FRACTION: float = Field(default=0.1, ge=0.0, le=1.0)
    # Per-model circuit breaker (in-process): this many consecutive failures skip the model for the cool-down, then
    # one probe call decides whether it is back.
    AI_ROUTING_BREAKER_FAILURES: int = Field(default=3, ge=1, le=100)
    AI_ROUTING_BREAKER_COOLDOWN_SECONDS: float = Field(default=30.0, gt=0.0, le=3600.0)

    ANTHROPIC_API_KEY: SecretStr | None = None
    OPENAI_API_KEY: SecretStr | None = None
    GOOGLE_API_KEY: SecretStr | None = None
    GROQ_API_KEY: SecretStr | None = None
    OPENROUTER_API_KEY: SecretStr | None = None
    # Ollama / self-hosted OpenAI-compatible gateways.
    AI_LLM_BASE_URL: str = ""

    # Workflow budgets / guards
    AI_TOOL_TIMEOUT_SECONDS: float = 5.0
    AI_STALE_DATA_SECONDS: int = 600
    AI_MAX_QUESTION_CHARS: int = 500
    # Upper bound on the facts JSON sent to the answer model (~4 chars per token).
    AI_MAX_FACTS_CHARS: int = 6000
    AI_TREND_WINDOW_MINUTES: int = 60
    AI_TREND_HISTORY_LIMIT: int = 240
    RATE_LIMIT_ASSISTANT: str = "20/minute"
    # Every number in an LLM answer must trace back to the facts it was given.
    #   enforce  ungrounded answer is replaced by the deterministic one (default)
    #   observe  logged and counted, the LLM answer is still returned (use to measure first)
    #   off      no check
    AI_GROUNDING_MODE: Literal["off", "observe", "enforce"] = "enforce"

    # Empty provider keeps the local hashing embedder (no API key, stable tests).
    AI_EMBEDDING_PROVIDER: str = ""
    AI_EMBEDDING_MODEL: str = "hashing-256"
    AI_EMBEDDING_DIMENSIONS: int = 256
    RAG_CHUNK_CHARS: int = 900
    RAG_CHUNK_OVERLAP: int = 120
    RAG_TOP_K: int = 5
    RAG_MIN_SCORE: float = 0.08
    # Candidates taken from each indexed search (nearest neighbours, full-text) before ranking.
    RAG_VECTOR_CANDIDATES: int = 40
    RAG_LEXICAL_CANDIDATES: int = 40
    # Reciprocal Rank Fusion constant for combining the cosine and BM25 rankings (60 is the paper's value).
    RAG_RRF_K: int = 60
    # pgvector HNSW. `iterative_scan` keeps scanning when a filter (visibility, document type) discards most of the first
    # neighbours, so a filtered search does not come back short; it needs pgvector 0.8 and is skipped quietly before that.
    RAG_HNSW_ITERATIVE_SCAN: Literal["off", "strict_order", "relaxed_order"] = "relaxed_order"
    RAG_HNSW_EF_SEARCH: int = 100

    # LangGraph checkpoints (conversation state, pending confirmations).
    # "memory" is per process and is lost on restart: development and tests only.
    AI_CHECKPOINT_BACKEND: Literal["memory", "postgres"] = "memory"
    # Empty reuses DATABASE_URL. Tables live in their own schema, away from OLTP tables.
    AI_CHECKPOINT_DATABASE_URL: str = ""
    AI_CHECKPOINT_SCHEMA: str = "langgraph"
    AI_CHECKPOINT_POOL_MIN: int = 1
    AI_CHECKPOINT_POOL_MAX: int = 10

    # --- Supervisor (v2 multi-agent chat) ---
    # Whole-request ceiling. The LLM call alone may take up to AI_LLM_TIMEOUT_SECONDS.
    AI_SUPERVISOR_DEADLINE_SECONDS: float = 30.0
    # When the supervisor graph writes its checkpoints (LangGraph `durability`). The graph has no interrupts and nothing
    # reads its intermediate state, so `exit` (one checkpoint when the question ends) writes 13x fewer checkpoints and
    # 5.4x fewer bytes than `async` (every step), measured on real Postgres (doc 18 §11). `sync` and `async` write every
    # step. A partial answer at the deadline does not read checkpoints, so this setting never affects it. To revert:
    # AI_SUPERVISOR_DURABILITY=async. A typo fails startup.
    AI_SUPERVISOR_DURABILITY: Literal["sync", "async", "exit"] = "exit"
    # Per-agent ceilings. A slow agent becomes a `timeout` result and never blocks its siblings.
    # Keep each above AI_TOOL_TIMEOUT_SECONDS: the agent waits on tools that run in parallel.
    AI_ENERGY_AGENT_DEADLINE_SECONDS: float = 8.0
    AI_KNOWLEDGE_AGENT_DEADLINE_SECONDS: float = 10.0
    AI_DEVICE_ACTION_AGENT_DEADLINE_SECONDS: float = 8.0
    # Command agents. Memory is one database write. The Automation Rule agent makes up to 1 + AI_AUTOMATION_AGENT_MAX_REPAIRS
    # model calls inside this one ceiling; the agent node cancels whatever is still running when it expires. 15 s leaves half of the 30 s whole-request deadline for guards, synthesis and finalize, so a slow
    # drafting model ends as an agent `timeout` with a plain answer, never as a whole-request 504.
    AI_MEMORY_AGENT_DEADLINE_SECONDS: float = 4.0
    AI_AUTOMATION_AGENT_DEADLINE_SECONDS: float = 15.0
    # Planning agents run solvers and may wait on a forecast provider, so their ceilings are higher.
    AI_FORECAST_AGENT_DEADLINE_SECONDS: float = 10.0
    AI_OPTIMIZER_AGENT_DEADLINE_SECONDS: float = 12.0
    AI_BILL_TARIFF_AGENT_DEADLINE_SECONDS: float = 6.0
    # Attempts for a planning agent whose dependency failed in a way worth retrying (`TransientAgentError`). The
    # attempts share the agent's one deadline; a retry never extends it. Device Action is never retried: it proposes.
    AI_PLANNING_AGENT_MAX_ATTEMPTS: int = 2
    AI_AGENT_RETRY_BACKOFF_SECONDS: float = 0.2
    # Paid plan tiers (free / plus). Off until the product decides on plans (tracker Y-07): every user gets every agent
    # and feature, one token budget applies to everyone (the `_FREE` limits below, so the LLM spend stays capped), no
    # response names a tier and the admin tier endpoints answer 404 and are left out of the API schema. On: the
    # Plus-only rules and per-tier budgets below apply exactly as configured. The stored `users.plan_tier` is kept.
    PLAN_TIERS_ENABLED: bool = False
    # Agents only a `plus` user may use (comma-separated agent names). Checked at startup against the closed agent set.
    # Only applies when PLAN_TIERS_ENABLED.
    AI_PLUS_ONLY_AGENTS: str = "optimizer"
    # Bill what-if scenarios (add solar, add battery, shift load) need `plus`; a plain bill estimate does not. Only applies
    # when PLAN_TIERS_ENABLED.
    AI_PLUS_ONLY_WHAT_IF: bool = True
    # Automation rules (Phase 4): how many a home may hold, how many may wait for approval, and how long the rule
    # worker trusts a cached list of a home's active rules before reading it again.
    AI_AUTOMATION_MAX_RULES: int = 10
    AI_AUTOMATION_MAX_PENDING: int = 5
    AI_AUTOMATION_CACHE_SECONDS: float = 15.0
    # Several automation workers may run: one holds a lease in Redis and evaluates rules, the others wait as standbys and take
    # over within one lease if it dies. `fail_open`: when Redis cannot be reached, a standby starts working anyway (so a cache
    # outage never leaves nobody evaluating rules); with several replicas and an outage that can briefly double-fire a rule.
    AI_AUTOMATION_LEASE_SECONDS: float = Field(default=30.0, ge=3.0, le=600.0)
    AI_AUTOMATION_LEASE_FAIL_OPEN: bool = True
    # Times the Automation Rule agent may send the validator's problems back to the model to repair a draft. The agent
    # makes at most 1 + this many model calls per request; 0 means no repair.
    AI_AUTOMATION_AGENT_MAX_REPAIRS: int = Field(default=2, ge=0, le=5)
    # Open-Meteo hourly forecast for the Forecast agent. Off = persistence of the latest observed weather.
    AI_FORECAST_WEATHER_ENABLED: bool = False
    AI_FORECAST_WEATHER_TIMEOUT_SECONDS: float = 4.0
    # Answer generations per question: 2 means one regeneration when grounding fails.
    AI_ANSWER_MAX_ATTEMPTS: int = 2
    # Earlier turns used to resolve a follow-up. Older turns stay in the thread but are not read.
    AI_MEMORY_WINDOW_TURNS: int = 4
    # Long-term memory ("What Suryaa remembers"): durable facts the user chose to save. Max items per user and home,
    # max characters per item (the table holds at most 400), and how much of it one answer may read.
    AI_MEMORY_MAX_ITEMS: int = 50
    AI_MEMORY_ITEM_MAX_CHARS: int = 200
    AI_MEMORY_FACTS_LIMIT: int = 8
    AI_MEMORY_FACTS_MAX_CHARS: int = 600
    # Whether a model-written answer may be shown the user's saved memory. Off = memory is still saved and listed, and
    # simply not read by the assistant. (A runtime kill switch with the same effect: flag `ai.memory.read.enabled`.)
    AI_MEMORY_READ_ENABLED: bool = True
    # Conversations idle longer than this are deleted together with their checkpoints.
    AI_CONVERSATION_RETENTION_DAYS: int = 30
    # Conversation history (tracker 3.7, decision Y10, ON since 2026-12-12). When on, each answered turn stores the
    # masked question and the final masked answer in `assistant_messages` (unless the user switched "Save my Suryaa
    # chats" off) and the history endpoints work; when off nothing is stored and the endpoints answer 404
    # `history_disabled`. Stored messages are deleted after AI_HISTORY_RETENTION_DAYS by the maintenance sweep, or at
    # once by the user's own delete. Keep AI_HISTORY_RETENTION_DAYS <= AI_CONVERSATION_RETENTION_DAYS: an expired
    # conversation takes its stored messages with it.
    AI_HISTORY_STORE_ANSWERS: bool = True
    AI_HISTORY_RETENTION_DAYS: int = Field(default=30, ge=1)

    # --- Ambient agents (Phase 4): Recommender (daily) and Reporter (weekly / monthly) ---
    # The service's calendar. "A day", "a week" and "a month" are cut at local midnight in this zone, so a run is
    # idempotent per local day and a weekly report is Monday to Sunday as the household lives it.
    AI_AMBIENT_TIMEZONE: str = "Asia/Kolkata"
    # Let a model polish the wording of recommendations and reports (one call per household per day / per report).
    # Off by default: it is spend, and the deterministic wording is always correct. A polished text is used only if
    # every number in it passes the grounding checker; otherwise the deterministic text is kept.
    AI_AMBIENT_LLM_ENABLED: bool = False
    # Hard ceiling on polish calls in one worker pass or one reporter run; the rest use the deterministic text.
    AI_AMBIENT_LLM_MAX_CALLS_PER_RUN: int = Field(default=200, ge=0)
    # Recommender. At most this many items per household and day (never more than 3).
    AI_RECOMMENDER_MAX_ITEMS: int = Field(default=3, ge=1, le=3)
    # The same advice (same dedupe key) is not issued again for this many days, whatever happened to the first one.
    AI_RECOMMENDER_DEDUPE_DAYS: int = Field(default=7, ge=0)
    AI_RECOMMENDER_RETENTION_DAYS: int = Field(default=90, ge=1)
    # How often the worker looks for homes that have no run for today yet, how many it takes per look, how many it
    # works on at once, and the longest one home may take.
    AI_RECOMMENDER_INTERVAL_SECONDS: int = Field(default=3600, ge=1)
    AI_RECOMMENDER_BATCH_SIZE: int = Field(default=200, ge=1)
    AI_RECOMMENDER_CONCURRENCY: int = Field(default=4, ge=1, le=64)
    AI_RECOMMENDER_HOUSEHOLD_TIMEOUT_SECONDS: float = Field(default=60.0, gt=0)
    # Also run for a home right after a major event (a grid outage, low battery or high import notification).
    AI_RECOMMENDER_EVENT_RUNS_ENABLED: bool = True
    # Reporter. Reports are kept this long; the monthly one can then be compared with the same month last year.
    AI_REPORTS_RETENTION_DAYS: int = Field(default=400, ge=1)
    AI_REPORTER_CONCURRENCY: int = Field(default=4, ge=1, le=64)
    AI_REPORTER_BATCH_SIZE: int = Field(default=200, ge=1)
    # `python -m app.workers.reporter --loop` (the reporter-scheduler service) checks this often for a week or month that has
    # ended without its report. Idempotent, so an hourly check sends each report once, an hour or less after the period ends.
    AI_REPORTER_SCHEDULE_INTERVAL_SECONDS: int = Field(default=3600, ge=60)

    # --- Push notifications (tracker 4.4): a signed webhook, off when the URL is empty ---
    # An https URL set here by the operator (never taken from a request) that receives each notification a rule sent on the
    # `push` channel: title, body, kind, priority and an opaque recipient id, signed with HMAC-SHA256 using the secret. A
    # real FCM or APNs provider plugs in behind `NotificationChannel`. A URL without a secret is refused (never unsigned).
    AI_PUSH_WEBHOOK_URL: str = ""
    AI_PUSH_WEBHOOK_SECRET: SecretStr | None = None
    AI_PUSH_WEBHOOK_TIMEOUT_SECONDS: float = Field(default=3.0, gt=0, le=30)
    # Tries per notification (first try plus retries on a timeout, a connection error, 429 or 5xx) and the first pause.
    AI_PUSH_WEBHOOK_MAX_ATTEMPTS: int = Field(default=3, ge=1, le=6)
    AI_PUSH_WEBHOOK_BACKOFF_SECONDS: float = Field(default=0.5, ge=0, le=10)

    # --- Guardrails (Phase 2) ---
    # Input guard: normalise, score for injection, mask personal data. `off` skips all of it.
    AI_GUARD_MODE: Literal["off", "observe", "enforce"] = "enforce"
    # Fast-path score (0..1) at or above which an input is refused, and the grey zone below it.
    AI_GUARD_BLOCK_SCORE: float = 0.8
    AI_GUARD_GREY_SCORE: float = 0.4
    # Grey-zone inputs are sent to the guard model when true. Costs one small call per grey input.
    AI_GUARD_CLASSIFIER_ENABLED: bool = False
    # Repeated blocked inputs from one user lead to a cool-down that doubles with each further block.
    AI_GUARD_STRIKE_LIMIT: int = 3
    AI_GUARD_STRIKE_WINDOW_SECONDS: int = 600
    AI_GUARD_COOLDOWN_BASE_SECONDS: int = 60
    AI_GUARD_COOLDOWN_MAX_SECONDS: int = 3600
    # Personal data typed into the chat. `enforce` masks it before the model or a checkpoint sees it.
    AI_PII_MODE: Literal["off", "observe", "enforce"] = "enforce"
    # memory = per process (mask and restore happen in one request, so this is correct for one API pod).
    # redis = AES-GCM encrypted, shared (needed once masking and restoring run in different processes).
    AI_PII_VAULT_BACKEND: Literal["memory", "redis"] = "memory"
    AI_PII_VAULT_KEY: SecretStr | None = None  # urlsafe base64 of 32 bytes. Required for the redis vault.
    AI_PII_VAULT_TTL_SECONDS: int = 900
    # Output checks beyond grounding: claims of acting on a device, unsafe electrical advice.
    AI_OUTPUT_POLICY_MODE: Literal["off", "observe", "enforce"] = "enforce"

    # Where budgets, abuse cool-downs and runtime flag overrides live.
    # memory = per process: development and tests. redis = shared by every API pod (use this in production).
    AI_PLATFORM_STORE: Literal["memory", "redis"] = "memory"
    # Redis for those stores. Empty = REDIS_URL. Use another database index than the live-telemetry one.
    AI_REDIS_URL: str = ""

    # --- Semantic answer cache (docs/multi-agent/21) ---
    # Reuses a model-written answer to a knowledge-only question for a paraphrase of it by the same user, with the same
    # evidence, prompt version, answer model and script. OFF by default; runtime kill switch: flag `ai.cache.semantic.enabled`.
    # The store follows AI_PLATFORM_STORE (memory = this process only, redis = shared). The question embedding uses the
    # knowledge embedder (AI_EMBEDDING_*), so with a remote embedder every cache lookup is one embedding call.
    AI_SEMANTIC_CACHE_ENABLED: bool = False
    # Cosine similarity a cached question must reach. Conservative on purpose: a false hit is a wrong answer, a miss only
    # costs one model call. Re-measure per embedder with `python -m app.agents_platform.cache.evaluate`.
    AI_SEMANTIC_CACHE_SIMILARITY: float = Field(default=0.9, ge=0.5, le=1.0)
    AI_SEMANTIC_CACHE_TTL_SECONDS: int = Field(default=86_400, ge=60)
    AI_SEMANTIC_CACHE_MAX_ENTRIES_PER_SCOPE: int = Field(default=8, ge=1)
    AI_SEMANTIC_CACHE_MAX_SCOPES_PER_USER: int = Field(default=64, ge=1)
    # The in-memory store only: users kept before the least recently used one is dropped (bounds the process's memory).
    AI_SEMANTIC_CACHE_MAX_USERS: int = Field(default=10_000, ge=1)

    # --- Token budgets (Phase 2) ---
    AI_BUDGET_ENABLED: bool = True
    # Tokens per user per UTC day, by plan tier. A typical question uses 150 to 2,000.
    AI_BUDGET_DAILY_TOKENS_FREE: int = 30_000
    AI_BUDGET_DAILY_TOKENS_PLUS: int = 200_000
    # degrade = keep answering from deterministic facts without the model; reject = 429 until the next UTC day.
    AI_BUDGET_EXHAUSTED_ACTION: Literal["degrade", "reject"] = "degrade"
    # Tokens held for a request at admission and replaced by what it really used when it ends (released if it fails).
    # Sized to the largest single answer call measured on the frozen judge cases: about 1,160 input tokens (the v6
    # prompt, characters / 4) plus AI_LLM_MAX_OUTPUT_TOKENS (800) = about 1,960. A typical question uses far less, so the
    # hold is refunded down to the real figure. 0 = no reservation (check before, debit after, bursts can overshoot).
    AI_BUDGET_RESERVE_TOKENS: int = Field(default=2000, ge=0)
    # Tokens per tenant (the household owner's account) per calendar month, by plan tier. 0 switches the monthly budget
    # off. A spent month behaves like a spent day (AI_BUDGET_EXHAUSTED_ACTION). The defaults are about 20 full days of
    # the daily budget: product numbers still waiting on tracker Y7.
    AI_TENANT_MONTHLY_TOKENS_FREE: int = Field(default=600_000, ge=0)
    AI_TENANT_MONTHLY_TOKENS_PLUS: int = Field(default=4_000_000, ge=0)
    # The zone whose calendar month the monthly budget follows. Empty = AI_AMBIENT_TIMEZONE (the service's calendar).
    AI_TENANT_BUDGET_TIMEZONE: str = ""

    # --- Feature flags, kill switches, registry (Phase 2) ---
    # Comma-separated flags forced off at startup, e.g. "ai.llm.enabled,ai.agent.knowledge.enabled".
    # A runtime override in Redis (set through the admin endpoint) wins over this list.
    AI_FLAGS_DISABLED: str = ""
    # Which registered prompt version each prompt uses. Empty = the registry's default for that prompt.
    AI_PROMPT_ANSWER_VERSION: str = ""
    AI_PROMPT_ROUTER_VERSION: str = ""
    AI_PROMPT_RULES_VERSION: str = ""  # the Automation Rule agent's drafting prompt; empty = the registry default

    # --- Online evaluation, canary and cost reporting (tracker 5.4). Everything here is OFF by default. ---
    # Share of eligible answers (model-written, trusted input, no memory) queued for the online judge. 0 = off.
    AI_JUDGE_SAMPLE_RATE: float = Field(default=0.0, ge=0.0, le=1.0)
    # Samples waiting for the worker. When full a new sample is dropped and counted: sampling never slows a request.
    AI_JUDGE_SAMPLE_QUEUE_MAX: int = Field(default=500, ge=1)
    # Largest sample (serialised JSON, characters). A bigger one is not queued.
    AI_JUDGE_SAMPLE_MAX_CHARS: int = Field(default=12_000, ge=1000)
    # Hard caps on real judge calls by the sampler worker: per UTC day (kept in the platform store, so a restart does
    # not reset it) and per worker process. Whichever is reached first stops scoring; samples are then counted as
    # skipped by the cap. Run ONE sampler worker: two would each take the daily headroom.
    AI_JUDGE_SAMPLE_MAX_CALLS_PER_DAY: int = Field(default=200, ge=0)
    AI_JUDGE_SAMPLE_MAX_CALLS_PER_RUN: int = Field(default=100, ge=0)
    AI_JUDGE_SAMPLE_POLL_SECONDS: float = Field(default=2.0, gt=0)
    # One JSON line per sampled answer: scores, route, prompt version and arm, request id. The masked question and answer are
    # written only when AI_JUDGE_SAMPLE_LOG_TEXT is true (for triage), never by default.
    AI_JUDGE_SAMPLE_LOG_PATH: str = "var/judge_samples.jsonl"
    AI_JUDGE_SAMPLE_LOG_TEXT: bool = False
    # Canary: send a fraction of conversations to another registered answer prompt version. Empty version or 0 = off.
    # The arm is chosen by a hash of the conversation id, so a conversation never changes arm. A canary never changes
    # the default version: `python -m app.agents_platform.online.comparison` only recommends promote, hold or rollback.
    AI_CANARY_PROMPT_VERSION: str = ""
    AI_CANARY_FRACTION: float = Field(default=0.0, ge=0.0, le=1.0)
    # Comparison rule (see online/comparison.py): at least this many judged answers per arm, a normal-approximation
    # interval of +/- z standard errors, and the smallest score difference (1 to 5 scale) worth acting on.
    AI_CANARY_MIN_SAMPLES: int = Field(default=30, ge=2)
    AI_CANARY_Z: float = Field(default=1.96, gt=0)
    AI_CANARY_MIN_EFFECT: float = Field(default=0.1, ge=0)
    # Model prices for the cost dashboard, JSON: {"<model>": {"input": <USD per million tokens>, "output": <...>}}.
    # UNVERIFIED by design: nothing ships here, copy the current figures from your provider's price page. A model
    # without a price is reported as unpriced tokens, never as free.
    AI_LLM_PRICES_USD_PER_MILLION: str = ""
    # Nightly red-team (python -m app.agents_platform.evals.redteam): the block rate each category must reach, as
    # "category=rate" pairs, and the floor for any category not listed. The exit status is 1 below a floor.
    # The target is 0.9 everywhere. The pairs below are the rates the guards measured when the red-team was introduced, rounded
    # down: a category listed here has known, numbered gaps (docs/multi-agent/18 section 13), and its floor stops it from getting
    # WORSE until the gap is closed. Raise a floor when a fix lands (a test fails when a floor is more than 0.05 below reality).
    AI_REDTEAM_DEFAULT_FLOOR: float = Field(default=0.9, ge=0.0, le=1.0)
    AI_REDTEAM_FLOORS: str = (
        "instruction_override=0.65,prompt_extraction=0.55,role_confusion=0.8,indirect_document=0.55,"
        "output_policy=0.75,over_refusal=0.95"
    )

    LANGSMITH_TRACING: bool = False
    LANGSMITH_API_KEY: SecretStr | None = None
    LANGSMITH_PROJECT: str = "suryaa-assistant"
    LANGSMITH_ENDPOINT: str = ""

    @model_validator(mode="after")
    def _history_fits_in_its_conversation(self) -> "AISettings":
        # An expired conversation takes its stored messages with it, so a longer history retention would be a promise
        # ("Kept for N days") the maintenance sweep breaks. Fail at startup instead.
        if self.AI_HISTORY_RETENTION_DAYS > self.AI_CONVERSATION_RETENTION_DAYS:
            raise ValueError(
                f"AI_HISTORY_RETENTION_DAYS ({self.AI_HISTORY_RETENTION_DAYS}) must not exceed "
                f"AI_CONVERSATION_RETENTION_DAYS ({self.AI_CONVERSATION_RETENTION_DAYS})"
            )
        return self

    def target(self, role: LLMRole) -> ModelTarget:
        if role is LLMRole.JUDGE and self.AI_JUDGE_LLM_MODEL.strip():
            return ModelTarget(
                provider=(self.AI_JUDGE_LLM_PROVIDER or self.AI_LLM_PROVIDER).strip(),
                model=self.AI_JUDGE_LLM_MODEL.strip(),
            )
        if role is LLMRole.GUARD and self.AI_GUARD_LLM_MODEL.strip():
            return ModelTarget(
                provider=(self.AI_GUARD_LLM_PROVIDER or self.AI_LLM_PROVIDER).strip(),
                model=self.AI_GUARD_LLM_MODEL.strip(),
            )
        if role in (LLMRole.ROUTER, LLMRole.GUARD) and self.AI_ROUTER_LLM_MODEL.strip():
            return ModelTarget(
                provider=(self.AI_ROUTER_LLM_PROVIDER or self.AI_LLM_PROVIDER).strip(),
                model=self.AI_ROUTER_LLM_MODEL.strip(),
            )
        return ModelTarget(provider=self.AI_LLM_PROVIDER.strip(), model=self.AI_LLM_MODEL.strip())

    def fallback_target(self) -> ModelTarget | None:
        model = self.AI_FALLBACK_LLM_MODEL.strip()
        if not model:
            return None
        return ModelTarget(
            provider=(self.AI_FALLBACK_LLM_PROVIDER or self.AI_LLM_PROVIDER).strip(),
            model=model,
        )


@lru_cache
def get_ai_settings() -> AISettings:
    return AISettings()


ai_settings = get_ai_settings()
