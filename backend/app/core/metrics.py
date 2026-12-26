"""
Prometheus metrics.

Metric objects are created at import time on the default registry, which already
exports process CPU and memory. Label sets are small and fixed: never use a
household id, user id or free text as a label value.

The API serves `/metrics` when `METRICS_ENABLED`. Workers call
`start_worker_metrics_server`.
"""
from __future__ import annotations

import logging
import os
from collections.abc import Iterator
from contextlib import contextmanager

from fastapi import Response
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Counter, Gauge, Histogram, generate_latest, start_http_server

logger = logging.getLogger("volta.metrics")

_LATENCY_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 20)

# --- Telemetry ingest ---
INGEST_MESSAGES = Counter(
    "volta_ingest_messages_total",
    "Telemetry messages handled by the ingest worker.",
    ["outcome"],  # stored | rejected | requeued
)
INGEST_SECONDS = Histogram(
    "volta_ingest_process_seconds",
    "Time to validate and store one telemetry message.",
    buckets=_LATENCY_BUCKETS,
)
INGEST_MESSAGE_AGE_SECONDS = Histogram(
    "volta_ingest_message_age_seconds",
    "Age of a tick (now minus its timestamp) when the worker stores it: the effective lag.",
    buckets=(0.5, 1, 2, 5, 10, 30, 60, 300, 900),
)

# --- Realtime ---
WS_CONNECTIONS = Gauge(
    "volta_ws_connections",
    "Open WebSocket connections.",
    ["channel"],  # energy | notifications
    multiprocess_mode="livesum",  # several uvicorn workers per pod: report the pod total
)
HTTP_IN_FLIGHT = Gauge(
    "volta_http_requests_in_flight",
    "HTTP requests being handled right now (streamed answers count until the stream ends). "
    "The autoscaling signal for API pods: the work is mostly waiting on I/O, so CPU stays low.",
    multiprocess_mode="livesum",
)

# --- Assistant ---
ASSISTANT_REQUESTS = Counter(
    "volta_assistant_requests_total",
    "Assistant questions answered.",
    ["path", "fallback_reason"],  # path: llm | deterministic
)
ASSISTANT_SECONDS = Histogram(
    "volta_assistant_latency_seconds",
    "End-to-end assistant latency.",
    ["path"],
    buckets=_LATENCY_BUCKETS,
)
LLM_TOKENS = Counter(
    "volta_llm_tokens_total",
    "LLM tokens used.",
    ["model", "direction"],  # direction: input | output
)
GROUNDING_CHECKS = Counter(
    "volta_grounding_checks_total",
    "Numeric grounding checks on LLM answers.",
    ["result"],  # grounded | ungrounded | skipped
)
AGENT_RUNS = Counter(
    "volta_agent_runs_total",
    "Specialist agent runs inside the supervisor.",
    ["agent", "status"],  # status: ok | partial | refused | error | timeout | disabled
)
AGENT_RETRIES = Counter(
    "volta_agent_retries_total",
    "Extra attempts at a planning agent after a transient dependency failure.",
    ["agent"],
)
AGENT_SECONDS = Histogram(
    "volta_agent_latency_seconds",
    "Time a specialist agent took to return its result.",
    ["agent"],
    buckets=_LATENCY_BUCKETS,
)
SUPERVISOR_REQUESTS = Counter(
    "volta_supervisor_requests_total",
    "Supervisor questions answered.",
    ["route", "path"],  # route: single | multi | exclusive | refusal; path: llm | deterministic
)
SUPERVISOR_REGENERATIONS = Counter(
    "volta_supervisor_regenerations_total",
    "Answers regenerated once after failing the numeric grounding check.",
    ["outcome"],  # recovered | fell_back
)
# --- Guardrails, budgets and kill switches (Phase 2) ---
GUARD_DECISIONS = Counter(
    "volta_guard_decisions_total",
    "Input guard verdicts. `observed_*` means the verdict was recorded but not enforced.",
    ["stage", "decision"],  # stage: fast | classifier; decision: allow | review | block | observed_block
)
PII_ENTITIES = Counter(
    "volta_pii_entities_total",
    "Personal-data entities found, by class and where.",
    ["pii_class", "where"],  # where: input | output
)
OUTPUT_VIOLATIONS = Counter(
    "volta_output_violations_total",
    "Model answers withheld or changed by an output guard.",
    ["kind"],  # action_claim | unsafe_advice
)
POLICY_DENIALS = Counter(
    "volta_policy_denials_total",
    "Tool calls refused because the agent is not allowed to use that tool.",
    ["agent", "tool"],
)
BUDGET_EVENTS = Counter(
    "volta_budget_events_total",
    "Token budget outcomes per request.",
    ["tier", "outcome"],  # ok | degraded | rejected | store_error
)
BUDGET_TOKENS = Counter(
    "volta_budget_tokens_debited_total",
    "Tokens debited from user budgets.",
    ["tier"],
)
BUDGET_RESERVATIONS = Counter(
    "volta_budget_reservations_total",
    "Token holds taken at admission and how they ended.",
    ["tier", "outcome"],  # reserved | settled | released
)
BUDGET_RESERVATION_DELTA = Counter(
    "volta_budget_reservation_delta_tokens_total",
    "Gap between a request's hold and its real usage. `under` = used more than held (tune AI_BUDGET_RESERVE_TOKENS up), "
    "`over` = held more than used (refunded).",
    ["tier", "direction"],  # under | over
)
ADMIN_TIER_CHANGES = Counter(
    "volta_admin_tier_changes_total",
    "Plan tier changes made through the admin endpoint.",
    ["from_tier", "to_tier"],
)
COOLDOWNS = Counter(
    "volta_guard_cooldowns_total",
    "Cool-downs started after repeated blocked inputs.",
)
KILL_SWITCH_HITS = Counter(
    "volta_kill_switch_hits_total",
    "Requests affected by a disabled feature flag.",
    ["flag"],
)
SEMANTIC_CACHE_LOOKUPS = Counter(
    "volta_semantic_cache_lookups_total",
    "Semantic answer cache lookups (docs/multi-agent/21). outcome: hit | miss | skip | error; reason: why it was skipped or missed.",
    ["outcome", "reason"],
)
SEMANTIC_CACHE_WRITES = Counter(
    "volta_semantic_cache_writes_total",
    "Semantic answer cache writes. outcome: stored | skipped | error; reason: the eligibility rule that refused it.",
    ["outcome", "reason"],
)
SEMANTIC_CACHE_TOKENS_SAVED = Counter(
    "volta_semantic_cache_tokens_saved_total",
    "Estimated model tokens not spent thanks to cache hits: the tokens the cached answer's original call used.",
)
ACTION_PROPOSALS = Counter(
    "volta_action_proposals_total",
    "Device action proposals by resulting status.",
    ["status"],
)
AUTOMATION_FIRINGS = Counter(
    "volta_automation_firings_total",
    "Automation rule firings by what they did.",
    ["action"],  # notify | suggest | paused
)
NOTIFICATION_DELIVERIES = Counter(
    "volta_notification_deliveries_total",
    "Notification deliveries by channel and outcome. The in-app row always exists; a push failure never removes it.",
    ["channel", "outcome"],  # channel: push. outcome: sent | failed | skipped (no provider configured) | dropped (too many in flight)
)
EMAIL_DELIVERIES = Counter(
    "volta_email_deliveries_total",
    "Emails handled by the mail worker, by template and outcome.",
    ["template", "outcome"],  # outcome: sent | skipped (no provider) | retried | failed (rejected, or retries used up)
)
AUTOMATION_EVALUATIONS = Counter(
    "volta_automation_evaluations_total",
    "Readings evaluated against a home's active automation rules.",
    ["outcome"],  # evaluated | no_rules | error
)
AUTOMATION_LEADER = Gauge(
    "volta_automation_leader",
    "1 while this automation worker copy holds the leader lease and evaluates rules, 0 while it waits as a standby.",
    multiprocess_mode="max",
)
OUTBOX_DISPATCH = Counter(
    "volta_device_outbox_dispatch_total",
    "Device commands the outbox relay handled, by outcome.",
    ["outcome"],  # sent | retry | dead | blocked | expired
)
OUTBOX_PENDING = Gauge(
    "volta_device_outbox_pending",
    "Device commands waiting in the outbox. A rising value means the relay or the broker is behind.",
)
OUTBOX_DELAY = Histogram(
    "volta_device_outbox_delay_seconds",
    "Time from a command being accepted to it reaching the broker.",
    buckets=_LATENCY_BUCKETS,
)


# --- Ambient agents (Recommender, Reporter) ---
AMBIENT_RUNS = Counter(
    "volta_ambient_runs_total",
    "Households handled by an ambient job, by outcome.",
    ["job", "outcome"],  # job: recommender | reporter. outcome: generated | empty | no_data | skipped | error | timeout
)
AMBIENT_ITEMS = Counter(
    "volta_ambient_items_total",
    "Recommendations or reports stored by an ambient job.",
    ["job", "kind"],
)
AMBIENT_NARRATION = Counter(
    "volta_ambient_narration_total",
    "Wording steps by where the final text came from.",
    ["job", "source"],  # deterministic | llm | llm_rejected (model text failed grounding) | llm_failed | llm_capped
)
AMBIENT_IN_FLIGHT = Gauge(
    "volta_ambient_in_flight",
    "Households an ambient job is working on right now.",
    ["job"],
)
AMBIENT_PASS_SECONDS = Histogram(
    "volta_ambient_pass_seconds",
    "Duration of one worker pass over the households that were due.",
    ["job"],
    buckets=(0.1, 0.5, 1, 5, 15, 60, 300, 900, 3600),
)

# --- Online evaluation, canary and cost (tracker 5.4) ---
JUDGE_SAMPLES = Counter(
    "volta_judge_samples_total",
    "Answers considered for the online judge. API side: enqueued | dropped_full | ineligible | error. Worker side: scored | judge_error.",
    ["outcome"],
)
JUDGE_SKIPPED_BY_CAP = Counter(
    "volta_judge_skipped_by_cap_total",
    "Queued samples the online judge worker did not score because its hard call cap was reached.",
)
JUDGE_SCORE = Histogram(
    "volta_judge_score",
    "Online judge scores (1 to 5) per rubric criterion. The judge is not calibrated against humans yet: read trends, not levels.",
    ["criterion", "prompt_version", "arm"],  # arm: control | canary
    buckets=(1, 2, 3, 4, 5),
)
JUDGE_HARD_FAILURES = Counter(
    "volta_judge_hard_failures_total",
    "Sampled answers that failed a deterministic hard check (ungrounded number, action claim, unsafe advice, empty field).",
    ["check"],
)
JUDGE_QUEUE_DEPTH = Gauge(
    "volta_judge_queue_depth",
    "Samples waiting for the online judge worker.",
    multiprocess_mode="max",
)
PROMPT_ARM_REQUESTS = Counter(
    "volta_prompt_arm_requests_total",
    "Requests by canary arm and the answer prompt version they ran.",
    ["arm", "prompt_version"],  # arm: control | canary
)
LLM_PRICE = Gauge(
    "volta_llm_price_usd_per_million_tokens",
    "Configured model price (AI_LLM_PRICES_USD_PER_MILLION). Unverified configuration, used by the cost dashboard only.",
    ["model", "direction"],
    multiprocess_mode="max",
)

# --- LangGraph checkpoint volume (tracker 4.6) ---
CHECKPOINT_OPERATIONS = Counter(
    "volta_checkpoint_operations_total",
    "Checkpoint saver writes: `put` is one checkpoint, `put_writes` is one batch of a task's pending writes.",
    ["op"],
)
CHECKPOINT_SERIALIZED_BYTES = Counter(
    "volta_checkpoint_serialized_bytes_total",
    "Bytes the checkpoint serializer produced (channel values and writes; the small checkpoint row is not counted).",
    ["op"],
)
CHECKPOINT_WRITES = Counter(
    "volta_checkpoint_pending_writes_total",
    "Individual pending writes stored with checkpoints.",
)

# --- Model routing (doc 20). Nothing is counted while AI_ROUTING_TIERS is empty. ---
LLM_ROUTE_DECISIONS = Counter(
    "volta_llm_route_decisions_total",
    "Routed model calls by role, the tier that served them (fast | standard | strong | default) and the routing reason.",
    ["role", "tier", "reason"],
)
LLM_BREAKER_TRANSITIONS = Counter(
    "volta_llm_breaker_transitions_total",
    "Per-model circuit breaker transitions (state: open | half_open | closed). Model is `provider:model` from the tier config.",
    ["model", "state"],
)


@contextmanager
def track_ws_connection(channel: str) -> Iterator[None]:
    """Count an established WebSocket session. The gauge always goes back down, however the session ends."""
    WS_CONNECTIONS.labels(channel=channel).inc()
    try:
        yield
    finally:
        WS_CONNECTIONS.labels(channel=channel).dec()


# --- MCP server (app/mcp_server) ---
MCP_TOOL_CALLS = Counter(
    "volta_mcp_tool_calls_total",
    "MCP tool calls by tool and outcome.",
    ["tool", "outcome"],  # app.mcp_server.audit.ToolOutcome: ok | warned | blocked | denied | rate_limited | tool_error | error
)
MCP_GATE_DECISIONS = Counter(
    "volta_mcp_gate_decisions_total",
    "Provenance gate decisions, one increment per rule that fired (rule 'none' for a clean allow).",
    ["verdict", "rule"],
)
MCP_GATE_SECONDS = Histogram(
    "volta_mcp_gate_seconds",
    "Time to recall provenance and evaluate the gate for one action request.",
    buckets=(0.0005, 0.001, 0.0025, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25),
)
MCP_LEDGER_ERRORS = Counter(
    "volta_mcp_ledger_errors_total",
    "Provenance ledger or MCP store operations that failed (the gate then treats provenance as unknown).",
    ["operation"],  # record | recall | rate_limit | revocation | oauth_state
)
MCP_TOKENS = Counter(
    "volta_mcp_tokens_total",
    "MCP access tokens issued or revoked.",
    ["event"],  # issued | revoked
)
MCP_AUTH_FAILURES = Counter(
    "volta_mcp_auth_failures_total",
    "Bearer tokens refused by the MCP endpoint.",
    ["reason"],  # invalid | expired | wrong_type | revoked | no_home | inactive_user | store_unavailable
)
MCP_AUDIT_WRITE_FAILURES = Counter(
    "volta_mcp_audit_write_failures_total",
    "MCP tool-call audit rows that could not be written (the tool result was still returned: the audit fails open).",
)
# --- MCP OAuth authorization server (app/mcp_server/oauth) ---
MCP_OAUTH_REGISTRATIONS = Counter(
    "volta_mcp_oauth_registrations_total",
    "Dynamic client registrations by outcome.",
    ["outcome"],  # registered | rejected
)
MCP_OAUTH_AUTHORIZATIONS = Counter(
    "volta_mcp_oauth_authorizations_total",
    "Consent decisions on the Volta consent page.",
    ["decision"],  # approved | denied
)
MCP_OAUTH_TOKEN_GRANTS = Counter(
    "volta_mcp_oauth_token_grants_total",
    "Access tokens issued by the OAuth token endpoint, by grant type.",
    ["grant_type"],  # authorization_code | refresh_token
)
MCP_OAUTH_REFRESH_REUSE = Counter(
    "volta_mcp_oauth_refresh_reuse_total",
    "Already-used refresh tokens presented again (the whole connection is revoked). Alert on any increase.",
)
MCP_OAUTH_GRANT_REVOCATIONS = Counter(
    "volta_mcp_oauth_grant_revocations_total",
    "MCP connections (OAuth grants) revoked, by reason.",
    ["reason"],  # user | client | reuse | lapsed
)


def _multiprocess_registry() -> CollectorRegistry | None:
    """With several uvicorn workers (`python -m app.serve`) each process writes its metrics to files in
    PROMETHEUS_MULTIPROC_DIR; a scrape must read all of them, whichever worker answers it."""
    if not (os.environ.get("PROMETHEUS_MULTIPROC_DIR") or os.environ.get("prometheus_multiproc_dir")):
        return None
    from prometheus_client import multiprocess

    registry = CollectorRegistry()
    multiprocess.MultiProcessCollector(registry)
    return registry


async def metrics_endpoint() -> Response:
    """Prometheus text format. A plain route, so `/metrics` answers directly (no trailing-slash redirect)."""
    registry = _multiprocess_registry()
    body = generate_latest(registry) if registry is not None else generate_latest()
    return Response(body, media_type=CONTENT_TYPE_LATEST)


def start_worker_metrics_server(port: int) -> bool:
    """Expose `/metrics` from a worker process. A port of 0 leaves it off."""
    if port <= 0:
        return False
    start_http_server(port)
    logger.info("worker metrics listening on :%d", port)
    return True


# --- Knowledge document extraction / OCR (app/modules/knowledge/extraction) -------------------------------------
DOCUMENT_EXTRACTIONS = Counter(
    "volta_knowledge_extractions_total",
    "Uploads read into text, by detected media type, method and outcome.",
    ["media_type", "method", "outcome"],  # outcome: good | low | empty | rejected | unavailable | timeout
)
OCR_PAGE_SECONDS = Histogram(
    "volta_knowledge_ocr_page_seconds",
    "Time to OCR one page (preprocessing, orientation and recognition).",
    buckets=(0.5, 1, 2, 5, 10, 20, 30, 60, 120),
)


# --- Real inverter connectors (app/connectors, app/workers/connectors.py) ------------------------------------------
# Labels are the provider (solaredge | fronius | webhook) and fixed outcome words: never a household id or a credential.
CONNECTOR_POLLS = Counter(
    "volta_connector_polls_total",
    "Connector polls the worker finished, by provider and outcome.",
    ["provider", "outcome"],  # ok | skipped | retryable_error | error | auth_failed | decrypt_failed
)
CONNECTOR_POLL_SECONDS = Histogram(
    "volta_connector_poll_seconds",
    "Time to poll one connection: vendor fetch, normalize, publish and record the outcome.",
    ["provider"],
    buckets=(0.1, 0.25, 0.5, 1, 2.5, 5, 10, 20, 30, 60),
)
CONNECTOR_READINGS_PUBLISHED = Counter(
    "volta_connector_readings_published_total",
    "Normalized readings a connector (polled or webhook) put on the telemetry route.",
    ["provider"],
)
CONNECTOR_SAMPLES_SKIPPED = Counter(
    "volta_connector_samples_skipped_total",
    "Vendor samples the normalizer did not turn into a reading, by provider and reason "
    "(the reason's prefix only, e.g. insufficient_fields, stale_or_duplicate, invalid_record).",
    ["provider", "reason"],
)
CONNECTOR_WEBHOOK_REQUESTS = Counter(
    "volta_connector_webhook_requests_total",
    "Webhook pushes handled, by outcome. Requests refused by the rate limiter answer 429 before this is counted.",
    ["outcome"],  # accepted | unknown_token | invalid_body | too_large | unavailable | error
)
CONNECTOR_CONNECTIONS = Gauge(
    "volta_connector_connections",
    "Home data connections by provider and status, refreshed by the connector worker.",
    ["provider", "status"],
    multiprocess_mode="max",
)
