# Volta.ai architecture

How the whole system fits together, as built on 2026-12-12. Mapped from the code, not from older docs.
`docs/ai_architecture.md` describes Phase 1 only and is out of date. Where they differ, this file is correct.

Volta.ai is a home-energy app for Indian rooftop-solar homes. It has two parts:

- A dashboard showing live solar, battery and grid data, bills, alerts and reports.
- Suryaa, an AI assistant that answers in plain words with the home's own numbers. It can propose device actions, and runs them only after the user confirms.

Contents

1. [System at a glance](#1-system-at-a-glance)
2. [Runtime services](#2-runtime-services)
3. [Data stores](#3-data-stores)
4. [End-to-end workflows](#4-end-to-end-workflows)
5. [Suryaa AI pipeline](#5-suryaa-ai-pipeline)
6. [Ambient agents](#6-ambient-agents-recommender-reporter-alerts-automation)
7. [Tariff and billing engine](#7-tariff-and-billing-engine)
8. [Authentication and access](#8-authentication-and-access)
9. [Email](#9-email)
10. [Frontend](#10-frontend)
11. [Simulator](#11-simulator)
12. [Backend API map](#12-backend-api-map)
13. [Observability](#13-observability)
14. [Repository layout](#14-repository-layout)
15. [Known gaps](#15-known-gaps)

---

## 1. System at a glance

```mermaid
flowchart LR
  subgraph Browser
    SPA[React SPA<br/>Vite :5173]
  end
  subgraph Edge
    GW[Traefik gateway<br/>optional, profile gateway]
  end
  subgraph API[FastAPI api :8000]
    REST[REST routers]
    WSE[/ws/energy/]
    WSN[/ws/notifications/]
    SSE[Suryaa SSE<br/>/v2/assistant/.../ask/stream]
  end
  SIM[Simulator<br/>:8765 dashboard] -- ticks + device acks --> MQ[(RabbitMQ)]
  SIM -- GET onboarding-profiles --> REST
  MQ -- telemetry.ingest --> ING[ingest-worker]
  MQ -- telemetry.automation --> AUTO[automation-worker]
  ING --> TS[(TimescaleDB<br/>telemetry_ticks)]
  ING --> RD[(Redis<br/>live snapshot + pub/sub)]
  RD --> WSE
  REST --> PG[(Postgres + pgvector)]
  REST --> TS
  SSE --> LLM[[LLM provider<br/>OpenRouter / Gemini / ...]]
  ALERT[alert-worker] --> PG
  ALERT --> RD
  RD --> WSN
  AMB[ambient<br/>recommender] --> PG
  REP[reporter-scheduler] --> PG
  REST & ALERT & REP -- email jobs --> MQ
  MQ -- suryaa.notifications --> MAIL[email-worker<br/>Celery] --> ESP[[Resend / SendGrid]]
  REST -- device command outbox --> PG
  OUT[outbox-relay] --> MQ
  MQ -- device.results --> DEV[device-worker] --> PG
  MQ -- simulator.device.commands --> SIM
  SPA -->|/api proxy| REST
  SPA --> WSE & WSN & SSE
```

The main path for data: **simulator → RabbitMQ → ingest-worker → TimescaleDB (history) + Redis (live) → API → browser.**
All features read from these two stores: dashboards, Suryaa, alerts, recommendations, reports and the bill engine.

Technology:

| Layer | Stack |
|---|---|
| Frontend | React 19, React Router 7, TanStack Query 5, Redux Toolkit 2, Tailwind 4, three.js (landing only), Vite 8, Vitest |
| Backend | Python 3.12, FastAPI, SQLAlchemy async, Alembic, LangGraph, LangChain providers, Celery, aio-pika |
| Data | PostgreSQL 16 + pgvector, TimescaleDB, Redis 7, RabbitMQ 3.13 |
| AI | LangGraph supervisor with specialist agents; OpenRouter / Gemini / Anthropic / OpenAI / Groq / Ollama via one gateway |
| Email | Resend or SendGrid through a Celery worker |
| Packaging | One backend image (`backend/Dockerfile`) for the API and every worker; a simulator image; Docker Compose |

---

## 2. Runtime services

`docker compose up -d --build --wait` starts everything below except the services marked *profile*.
Every Python service uses the same image (`volta-backend:local`) with a different command.

| Service | Command | Kind | What it does |
|---|---|---|---|
| `postgres` | pgvector/pg16, host port 5434 | store | Users, homes, onboarding, notifications, AI data, reports, LangGraph checkpoints, document chunks |
| `timescaledb` | timescale pg16, port 5433 | store | `telemetry_ticks` hypertable (90-day retention, compressed) |
| `redis` | redis 7, port 6379 | store | db0 live snapshots + pub/sub, db1 rate limits, db2 AI platform store |
| `rabbitmq` | 3.13 management, ports 5672 / 15672 | broker | Telemetry, device commands, Celery email queue |
| `migrate` | `alembic upgrade head` + checkpointer setup | one-shot | Runs before the API and workers start |
| `api` | `python -m app.serve`, port 8000 | HTTP | REST, WebSockets, SSE, `/metrics`, `/health`, `/ready` |
| `ingest-worker` | `app.workers.ingest` | queue consumer | Telemetry batches → Timescale, then Redis snapshot + publish |
| `automation-worker` | `app.workers.automation` | queue consumer (leader) | Runs users' approved automation rules on every tick |
| `alert-worker` | `app.workers.alerts` | loop, 60 s (leader) | Alert checks for every home, releases emails held for quiet hours |
| `ambient` | `app.workers.recommender` | loop | Daily recommendations per home, plus a re-run after major events |
| `reporter-scheduler` | `app.workers.reporter --loop` | loop, 1 h | Weekly (Mon–Sun) and monthly reports per home, emailed once each |
| `email-worker` | Celery, queue `suryaa.notifications` | queue consumer | Sends every email through Resend or SendGrid |
| `outbox-relay` | `device_action.outbox_relay` | loop, 2 s | Retries device commands from the transactional outbox |
| `device-worker` | `app.workers.device_commands` | queue consumer + 5 s sweep | Records each device acknowledgement (`device.results`) as applied or failed, with audit rows and notifications; fails commands not acknowledged within 30 s of sending |
| `action-maintenance` | shell loop, hourly | loop | Expires proposals, prunes action checkpoints, deletes idle conversations and anything past retention (chat history, expired memory, recommendations, reports) |
| `simulator` | `simulator.main --dashboard`, port 8765 | generator | One reading per second per home, from completed onboarding profiles; applies device commands and acknowledges each one |
| `reporter` *(profile `reports`)* | `app.workers.reporter --period weekly` | one-shot | Manual re-runs, e.g. `--household-id` after a fix |
| `judge-sampler` *(profile `judge`)* | `app.workers.judge_sampler` | loop | Online answer grading. **Spends LLM credit** |
| `gateway` *(profile `gateway`)* | Traefik v3, port 8088 / 8443 | edge | TLS, strips `/api`, rate limit, security headers |
| `prometheus`, `grafana` *(profile `observability`)* | ports 9090 / 3000 | monitoring | Metrics, alert rules, cost/quality dashboard |

The frontend has no container. It runs with `npm run dev` on :5173 and proxies `/api` to :8000.

`scripts/dev-up.sh` is the older local-venv flow: Docker runs only `postgres`, `timescaledb`, `redis`, `rabbitmq` and the one-shot `migrate`, and the API (uvicorn `--reload`), ingest worker and simulator run from local venvs. It refuses to start while the compose `api`, `simulator` or `ingest-worker` is running or :8000 is busy. No other worker runs in that mode: a confirmed device action stays `queued` (nothing records the device's acknowledgement or times it out), automation rules are not evaluated, no alerts, recommendations or reports are produced on a schedule, and queued emails are not sent.

---

## 3. Data stores

### PostgreSQL (`volta_auth`)

| Area | Tables |
|---|---|
| Auth | `users` (plan_tier, is_admin, email_verified_at, email_reports_enabled, assistant_history_enabled), `refresh_tokens` (hashed; `replaced_by_id` links a rotated token to its successor), `auth_providers`, `password_reset_tokens`, `email_verification_tokens` |
| Homes | `solar_systems` (one row per home: household_id, is_primary, is_complete), `battery_configs`, `grid_configs` (tariff: slabs, ToD windows, metering mode), `tracked_appliances` |
| Suryaa | `assistant_conversations`, `assistant_messages` (masked chat history, 30 days; on by default, skipped for users who turn off "Save my Suryaa chats", `users.assistant_history_enabled`), `assistant_feedback`, `user_memory_items` |
| Knowledge | `knowledge_documents`, `knowledge_chunks` (`vector(256)` HNSW + `tsvector` GIN), `knowledge_reviews`, `bill_extractions` |
| Notifications | `home_notifications` (partial unique index: one open alert per kind), `home_alert_states` (hysteresis), `notification_preferences` |
| Automation | `automation_rule_defs` (v2 DSL), `automation_home_settings` (kill switch), `automation_rules` (v1, legacy) |
| Device actions | `action_proposals`, `action_audit_events`, `device_overrides`, `device_command_outbox` |
| Ambient | `recommendations`, `recommender_runs` (one per home per day), `reports` (one per home per period) |
| Support | `support_requests` |
| LangGraph | schema `langgraph` (checkpoints) |

Migrations live in `backend/alembic/versions/` and are written by hand. The chain must have a single head (`alembic heads`); it is `2026121201` (`users.assistant_history_enabled`), after `2026120801` (`refresh_tokens.replaced_by_id`).

### TimescaleDB (`volta_ts`)

- One hypertable, `telemetry_ticks` (`time`, `household_id`, the main numeric columns and the full JSON `payload`).
- `ensure_schema` creates it when the API starts, with compression and 90-day retention.
- Daily and hourly figures are computed by query (`daily_aggregate.py`, `hourly_aggregate.py`, `time_bucket`).

### Redis

| Key / channel | Use |
|---|---|
| `volta:live:{hid}`, `volta:live:ts:{hid}`, channel `volta:live:ch:{hid}` | Latest reading per home. A Lua script stores it only if it is newer than the stored one, then publishes |
| `volta:notify:ch:{hid}`, `volta:notify:list:*` | Notification push and a 30 s list cache |
| `volta:ai:*` | Conversation locks, worker leader leases, abuse strikes, PII vault, semantic cache, token budgets, live feature flags, judge queue |
| `volta:ratelimit*` | SlowAPI rate limits |

### RabbitMQ

| Exchange → queue | Producer | Consumer |
|---|---|---|
| `telemetry` → `telemetry.ingest` (DLQ `telemetry.ingest.dead`) | simulator | ingest-worker |
| `telemetry` → `telemetry.automation` (TTL 60 s) | simulator | automation-worker |
| `device.commands` → `device.commands` | API / outbox-relay | device-worker |
| `device.commands` → `simulator.device.commands` | API / outbox-relay | simulator |
| `device.commands` → `device.results` (key `device.result`) | simulator (acknowledgements) | device-worker |
| Celery `suryaa.notifications` | API, alert-worker, reporter | email-worker |

---

## 4. End-to-end workflows

### 4.1 Sign-up and onboarding

1. `/register` → `POST /auth/signup` creates the user and queues a `welcome_verify` email. The user is then logged in (refresh cookie + in-memory access token).
2. `/onboarding` runs a 6-step wizard: panels, inverter, battery, grid and tariff, appliances, review. Each step is a `PUT /onboarding/*` call, and the last is `POST /onboarding/complete`, which sets `solar_systems.is_complete`.
3. The simulator asks `GET /energy/onboarding-profiles` every 15 s. It starts a generator for each new completed home, rebuilds a home whose profile changed (battery level, totals and today's counters carry over), and stops homes that were removed.
4. A user can add more homes (`/onboarding?new=1`). The selected home is stored per user in localStorage. Every API call and the live socket carry `household_id`.

### 4.2 Live telemetry

```
simulator.step() → RabbitMQ telemetry.ingest → ingest-worker (batch)
   → TimescaleDB upsert (commit) → ack → Redis set_and_publish (Lua: newer only)
   → API /ws/energy relays channel volta:live:ch:{hid} → LiveSocket → TanStack cache qk.energy.live(h)
```

- The socket sends a snapshot on connect, then each new reading.
- Without a socket, the page polls `GET /energy/me/live` every 60 s.
- Freshness labels come from the reading's own timestamp: "Live" when under 30 s old, "Data N min old", or "Offline · last data HH:MM" after 15 min, shown in the home's zone.
- "Today" is the home's calendar day. The zone is the tick's `location.timezone`. If the tick has only a UTC timestamp, the home's zone (IST) is used.

### 4.3 Suryaa question

```
Composer → POST /v2/assistant/{hid}/ask/stream (SSE)
   → admission (rate limit, abuse cool-down, kill switches, token budget)
   → guard + PII mask → classify → plan → agents in parallel → synthesize → output gate (policy + grounding)
   → SSE status events … final answer → AnswerCard (summary first, details, evidence on demand, 👍/👎)
```

Section 5 has the details.

### 4.4 Device action (always user-confirmed)

1. Suryaa (or a rule) creates a proposal. `safety.py` checks it:
   - home owner
   - kill switch
   - critical device
   - battery reserve
   - inverter capacity
   - duplicates
   - level limits
2. The UI shows a ConfirmationCard with each check and a 120 s countdown.
3. `POST /assistant/actions/{id}/confirm` runs the checks again on live data. In the same transaction it writes a `device_command_outbox` row and sets the proposal to `queued`.
4. After the response, `dispatch_now` publishes the command. `outbox-relay` retries anything left over. A command is refused if the kill switch is on or the home is paused, and dropped after 300 s.
5. RabbitMQ delivers it to the simulator. The simulator applies it, or refuses it (`unknown_device`, `not_controllable`, `exceeds_inverter_capacity`, `invalid_command`, `home_not_simulated`). It then publishes an acknowledgement (`device.commands`, key `device.result`, durable queue `device.results`); an applied one carries the power the device drew on the next tick.
6. device-worker consumes the acknowledgement and records the real outcome (`device_action/results.py`): the proposal becomes `applied` (audit row + device override) or `failed` (audit row + `device_command_failed` notification, with the device's reason). Duplicate or mismatched acks change nothing; an ack that contradicts how the proposal already ended (for example after a cancel) is kept as one `late_result` audit row and changes nothing else.
7. No acknowledgement within `DEVICE_COMMAND_ACK_TIMEOUT_SECONDS` (30 s, swept every 5 s) fails the command with "did not confirm in time". If the device confirms *applied* after that, the record is corrected to applied (`applied_late` audit row) and the user is notified that the device is running (`device_command_applied_late`). While a command is queued, the ConfirmationCard polls `GET /assistant/actions/{id}` every 2 s (for at most 3 min) and shows "Waiting for the device to confirm…", then the real result.
8. `DEVICE_COMMAND_RESULT_MODE=virtual` keeps the old rule-based result for environments with no device.

### 4.5 Alerts

1. Every 60 s, `alert-worker` reads each home's latest reading and runs `evaluate_home`. Each alert has a sustain time, a hysteresis clear margin and a cooldown, and its state is kept in `home_alert_states`.
2. Alert kinds:
   - power cut and restore
   - low battery, below reserve
   - inverter fault or offline in daylight
   - sensor offline
   - high grid import
   - low solar, daily underperformance
   - voltage outside 207–253 V
   - frequency outside 49.5–50.5 Hz
3. A new alert is saved in `home_notifications`, pushed over Redis to `/ws/notifications`, and emailed:
   - Critical alerts are always emailed.
   - Other alerts follow the user's notification preferences, and quiet hours hold the email until later.
4. "Check now" on the Alerts page runs the same evaluation immediately (`POST /assistant/notifications/scan`).

### 4.6 Recommendations

1. `ambient` (hourly loop) handles each home that has no run for today (IST). It runs again after a major event such as a power cut, low battery or high import.
2. Signals come from the Forecast and Optimizer agents and 7 days of history. A deterministic engine keeps at most 3 suggestions, removes repeats from the last 7 days, and checks that each fits the home.
3. The UI reads `/v2/assistant/recommendations`. Users can mark one done, dismiss it or snooze it, and see past ones in the history.

### 4.7 Weekly and monthly reports

1. `reporter-scheduler` wakes every hour (`AI_REPORTER_SCHEDULE_INTERVAL_SECONDS`, 3600) and once at start, so a stack that was down catches up. It builds the last complete week (Mon–Sun) and calendar month in IST for every home that has none yet. Reports are idempotent: unique per home and period.
2. Each report contains:
   - totals and the peak day
   - comparison with the previous period
   - up to 3 insights
   - honest data coverage
   - a bill estimate from the shared tariff engine, on the home's own tariff settings when it has them (section 7)
3. Each new report is emailed once (`report` template, one-click unsubscribe), unless `EMAIL_REPORTS_ENABLED` is off or the user has turned report emails off.
4. The UI reads `/v2/assistant/reports` on the Reports page.

Before 2026-12-08 nothing scheduled the reporter, so no reports or report emails were ever produced.

### 4.8 Bills and what-if

1. The user uploads a bill on the Bills page (`POST /knowledge/documents`, type `electricity_bill`). The text is extracted and the bill fields are parsed.
2. `GET /bills/{id}/check` prices the metered units for the bill period on the home's tariff and compares the result with the bill line by line. A difference is flagged only above max(₹100, 5%).
3. `POST /energy/me/what-if` prices extra panels and/or a battery on the home's own tariff and load. It returns:
   - payback, NPV and IRR
   - the PM Surya Ghar subsidy
   - a warning when the system exceeds the sanctioned load
   - a list of every assumption

---

## 5. Suryaa AI pipeline

Code: `backend/app/agents_platform/` (v2). Shared domain logic, tools and prompts: `backend/app/modules/assistant/`.

```mermaid
flowchart TD
  A[POST /v2/assistant/:hid/ask/stream] --> B[Admission<br/>rate limit · abuse · flags · budget]
  B --> C[input_guard<br/>normalise · injection · PII mask]
  C --> D[classify<br/>commands → rules → follow-ups → router LLM]
  D --> E[plan<br/>deterministic, ≤4 agents]
  E --> F1[energy_insight]
  E --> F2[knowledge]
  E --> F3[forecast]
  E --> F4[optimizer · Plus]
  E --> F5[bill_tariff]
  E --> F6[device_action]
  E --> F7[memory]
  E --> F8[automation_rule]
  F1 & F2 & F3 & F4 & F5 & F6 & F7 & F8 --> G[join]
  G --> H[synthesize<br/>deterministic drafts or one ANSWER LLM call]
  H --> I[output_gate<br/>policy + grounding: every number must be in the facts]
  I -->|fail twice| J[deterministic fallback]
  I --> K[finalize<br/>restore PII · debit budget · history · judge sample]
  J --> K
  K --> L[SSE final]
```

| Stage | Key points | Code |
|---|---|---|
| Classify | Commands such as "remember…" and "notify me when…" first, then keyword rules (no LLM), then follow-ups from the last 4 turns, then the router LLM. Small talk ("Hi") gets a direct reply with no data and no boxes | `orchestration/command_intents.py`, `modules/assistant/domain/intents.py` |
| Plan | Device control, remember and automation rules run alone. Document questions go to Knowledge. Forecast, optimise and bill questions go to the planning agents. Everything else goes to EnergyInsight | `orchestration/planner.py` |
| Agents | Each one returns facts, analytics, freshness, citations, proposals and a draft. Tools are bound to the household, so the model never chooses a home | `agents/*`, `guardrails/policy.py` |
| Tools | `get_live_energy_state`, `get_battery_status`, `get_grid_status`, `get_device_readings`, `get_weather_data`, `get_daily_energy_summary`, `get_hourly_energy_summary`, `get_recent_trend`, `get_household_profile`, `search_knowledge` | `modules/assistant/tools/registry.py` |
| Answer | `format` (chat, fact, advice, plan, action, document) is chosen by code. Answers lead with `summary`. `evidence[]` is built by code from the facts | `domain/answer_format.py`, `domain/evidence.py` |
| Safety | Output policy (no claimed actions, no unsafe advice). Grounding enforces that every number appears in the facts. One retry, then the deterministic fallback | `guardrails/output_guard.py`, `domain/grounding.py` |
| Streaming | SSE `status` events while working, then one `final` answer that has already been checked. The client times out at 35 s | `orchestration/events.py`, `frontend/src/features/suryaa/stream.ts` |
| Models | Roles: router, answer, guard, judge. Fast / standard / strong tiers with a circuit breaker and a downgrade when budget is low. Default provider is Gemini flash-lite; OpenRouter is supported | `ai/llm/*` |
| Prompts | Answer prompt default `2026-12-04.v7` (summary first, sections by format) since 2026-12-08; v4–v6 stay registered for rollback (`AI_PROMPT_ANSWER_VERSION`). Canary through `AI_CANARY_PROMPT_VERSION` | `modules/assistant/prompts.py`, `registry/*` |
| Memory | Short term: the last 4 turns (checkpoint). Long term: `user_memory_items`, at most 8 facts in the prompt; the user can edit them on the Suryaa page | `memory_store/*` |
| History | On by default (`AI_HISTORY_STORE_ANSWERS`, decision Y10, 2026-12-12). Each answered turn is stored masked (taken before PII restore) in `assistant_messages` for `AI_HISTORY_RETENTION_DAYS` (30; keep it ≤ `AI_CONVERSATION_RETENTION_DAYS`). Never stored: blocked inputs, and turns of a user who switched "Save my Suryaa chats" off (`users.assistant_history_enabled`; off stops new saves only). Owner-only list, export and delete; erased with the account. With the server switch off, every history endpoint except `settings` answers 404 `history_disabled` and the hourly sweep deletes every stored message | `history/*`, `api/history.py` |
| Knowledge (RAG) | Chunk (900 chars / 120 overlap) → PII mask, quarantine of injection-like text → 256-dimension embedding. Search: pgvector + full text, fused with RRF, boosted by brand / DISCOM / recency, MMR dedupe | `modules/knowledge/*` |
| Budgets | Daily token budget per user and tier (free / plus); Plus-only agents | `agents_platform/budgets/*` |
| Feedback | 👍/👎 with a reason → `assistant_feedback` | `api/feedback.py` |
| Evals | Offline: smoke, parity, routing replay, red team, judge rubric. Online: sampled answers → judge-sampler (costs credit) | `agents_platform/evals/*` |

The v1 assistant (`/assistant/*/ask`, `modules/assistant/graph`) still exists for compatibility. The React app uses only v2.

---

## 6. Ambient agents (recommender, reporter, alerts, automation)

| Agent | Trigger | Output | Idempotency |
|---|---|---|---|
| Recommender (`ambient/recommender/*`) | `ambient` loop; daily per home + after events | `recommendations` | `recommender_runs` (home + day key) |
| Reporter (`ambient/reporter/*`) | `reporter-scheduler`, hourly check | `reports` + `report` email | unique (home, kind, period start) |
| Alerts (`domain/alerts.py`, `ops/alerting.py`) | `alert-worker` every 60 s, "Check now" | `home_notifications` + push + email | `home_alert_states` + partial unique index |
| Automation (`automation/executor.py`) | each tick on `telemetry.automation` | notifications or suggested actions (never a direct command) | rule state machine and fingerprint of the approved rule |

Narration (wording polish by an LLM) is off by default (`AI_AMBIENT_LLM_ENABLED=false`), so these agents spend no credit.

Automation rules:
- Rules are written in plain words on the Rule builder page.
- The page turns the text into the rule DSL, does a dry run on past readings, and stores the rule as pending.
- The user must approve it. Pending rules expire after 24 h.
- A per-home kill switch stops all automation for that home.

---

## 7. Tariff and billing engine

There is one engine for every ₹ figure: `backend/app/agents_platform/agents/bill_tariff/`.

- **Tariff tables** (`tables.py`, `tariffs/*.json`):
  - Presets for MSEDCL, BESCOM, TPDDL and a generic table, plus each home's own settings (`grid_configs`).
  - Tables are versioned and checked for overlapping dates.
  - They are marked `verified:false` because they are illustrative, not official tariff orders.
- **Calculator**: telescopic slabs, fixed charge, electricity duty, fuel adjustment (FAC), time-of-day bands, and settlement by metering type:
  - Net metering: 1:1 offset, with surplus at the APPC rate.
  - Net billing or gross metering: export or feed-in credit.
  - No export: no credit.
- **Savings**: `bill without solar − bill with solar`, both on the same table. Used by Overview, daily summaries and Suryaa.
- **What-if**: `whatif.py` and `investment.py`. Payback, NPV and IRR over 25 years. PM Surya Ghar subsidy (₹30k/kW for 2 kW, ₹18k for the 3rd kW, cap ₹78k). Every assumption is listed in the result.
- **Bill check**: `modules/billing/service.py`.
- **Net-metering bank** (`banking.py`, `GET /energy/me/net-metering`, Bills page card): each billing cycle, export plus units carried in offsets import 1:1 and the leftover is banked. At the end of the settlement year (March by default, a tariff setting) the leftover is paid at the APPC-like rate. The count starts from the later of the settlement-year start and the oldest stored day (90-day history), and says so when earlier banking is unknown.

Weekly and monthly reports, Suryaa's bill answers and the recommender's "use surplus" tip also price on the home's own table (`home.py` `select_home_table`; the workers load the settings through `ambient/home_tariff.py`). A home without saved settings falls back to its DISCOM table, then the profile's flat rate settled by its meter type, then the generic table, flagged as a fallback.

The "use surplus" tip is valued by `self_use_value` and sent only when it saves at least ₹2. Under net metering (exports already offset imports 1:1) and gross metering (every unit is sold anyway) it is worth about ₹0, so those homes don't get it. With no tariff or history, it is gated on the home's traits instead (net billing, no export or a ToD tariff) and claims no rupee value.

---

## 8. Authentication and access

- **Access token**: HS256 JWT, valid 15 min, kept in Redux memory only. Sent as `Authorization: Bearer …`. WebSockets pass it as `?token=`.
- **Refresh token**: random and opaque, stored hashed, valid 7 days.
  - The browser keeps it in the httpOnly cookie `volta_rt` (path `/api/auth`, Secure, SameSite=strict). The client opts in with `X-Auth-Transport: cookie`, and the Origin is checked.
  - Every refresh rotates it, and the old row links to its successor (`replaced_by_id`). Reusing an old token revokes all of that user's sessions (theft signal), except within 30 s of the rotation (`REFRESH_TOKEN_REUSE_GRACE_SECONDS`, 0 turns it off) while the successor is still active (a reload cut the response off): then the unused successor is revoked and a fresh pair issued.
  - A password change or a password reset signs every device out.
  - In the frontend, refreshes are single-flight per tab and locked across tabs (`navigator.locks`). Tokens and logout are shared between tabs over a BroadcastChannel.
- **Google sign-in**: state cookie and JWKS check. A Google account whose email is not verified must confirm the existing password before linking.
- **Admin**: `users.is_admin`, or an email in `SURYAA_ADMIN_EMAILS` that has been verified.
- **Homes**:
  - `household_id` must belong to the caller; otherwise the API returns 404 (it does not reveal that the home exists).
  - An unfinished onboarding returns 403.
  - With no `household_id`, the primary home is used.
- **Account**:
  - `PATCH /auth/me` (profile), `POST /auth/me/password`.
  - `GET /auth/me/export`: a full data export, with a test that every personal table is covered.
  - `DELETE /auth/me`: needs the password, or the typed email for Google-only accounts. Erasure covers every personal table, enforced by an invariant test.

---

## 9. Email

```
event → DeferredMailer (queues after the DB commit, dropped on rollback) → Celery queue suryaa.notifications
      → email-worker → Resend (idempotency key) or SendGrid → user
```

| Template | Sent when |
|---|---|
| `welcome_verify` / `email_verification` | Sign-up / resend verification |
| `welcome` | First Google sign-in |
| `password_reset`, `password_changed` | Reset request / password changed |
| `critical_alert`, `notification` | Alerts (critical are always sent; others follow preferences and quiet hours) |
| `report` | A new weekly or monthly report (unsubscribe link) |
| `support_request`, `support_ack` | Contact form |

- Provider: `EMAIL_PROVIDER`, or auto-detected from whichever key is set. With no provider configured, emails are skipped without error.
- Retries: 3, with a backoff of 30 s × 2ⁿ.
- Test from the CLI: `python -m app.modules.mail status|send-test`.

---

## 10. Frontend

`frontend/src/`. Every page is lazy-loaded. The routes are in `app/router.tsx`.

| Area | Routes |
|---|---|
| Marketing | `/`, `/how-it-works`, `/suryaa`, `/safety`, `/installers`, `/pricing`, `/contact` |
| Auth | `/login`, `/register`, `/forgot-password`, `/reset-password`, `/verify-email`, `/auth/callback` |
| Onboarding | `/onboarding/:step?` |
| App | `/app` Overview · `/app/flow` Live Flow · `/app/suryaa` · `/app/insights` · `/app/recommendations` · `/app/bills` · `/app/bills/what-if` · `/app/automation` · `/app/automation/new` · `/app/alerts` · `/app/alerts/outage` · `/app/reports` · `/app/documents` · `/app/settings` (profile, tariff, notifications, privacy & data) · `/app/admin` |

- **Guards**:
  - `RequireAuth` picks the active home with `HouseholdGate`.
  - `RequireOnboarded` sends unfinished users to onboarding.
  - `RequireAdmin` protects the admin page.
- **Data**:
  - `api/http.ts`: one `request()`. On a 401 it refreshes once and retries once.
  - TanStack Query keys carry the home id (`api/queryKeys.ts`), so switching homes never shows another home's data.
- **Live**: `features/energy/liveSocket.ts`. Reconnects with backoff (capped at 30 s, with jitter). Close code 4401 triggers a refresh and reconnect.
- **Suryaa**:
  - A floating widget, plus the full page with conversation history, memory and a live-context panel.
  - The account-wide "Save my Suryaa chats" toggle is in Settings > Privacy & data (`pages/app/settings/AccessSettings.tsx`). When it is off, the conversation list says so and links there.
  - `AnswerCard` shows the summary first. Details, "why" and evidence are shown when asked.
  - `ConfirmationCard` handles device actions and, once one is sent, polls until the device confirms (section 4.4).
- **Page titles and 404**: `components/app/DocumentTitle.tsx` sets the tab title ("Pricing · Volta.ai") on the landing, marketing, auth, onboarding and 404 pages; pages under `/app` set none. Unknown URLs, public or under `/app`, show `NotFoundPage`, whose main link goes to `/app` for signed-in users and to `/` for visitors.
- **Footer**: links only to pages that exist (`FooterLink.href` is required). There are no About, Careers, Privacy, Terms or Security pages, and the register form has no terms checkbox (section 15).
- **State (Redux)**: auth, household, suryaa, ui, theme, story. Server data is in TanStack Query.
- **Checks**: `npm run typecheck`, `npm run lint`, `npm test` (43 logic test files), `npm run build`.

---

## 11. Simulator

`simulator/`. Physics-based generator for each home:

- **Sun**: sun position and clear-sky model.
- **Weather**: Open-Meteo live, or Pune-calibrated synthetic weather.
- **PV**: temperature, soiling, shading, clipping, cloud ramps.
- **Building**: thermal model with a 6 h lag, which drives AC use.
- **Devices**: physics per device (fridge, AC, geyser, pump, washer, EV).
- **Battery**: LFP with C-rate limit, CC/CV taper, self-discharge, reserve.
- **Grid**: outages, load shedding, voltage rise from export, frequency, ToU tariff.

How it runs:
- **Homes**: from `GET /energy/onboarding-profiles` (X-Ingest-Token). Every 15 s new homes are started, removed ones stopped, and edited ones rebuilt with their running state carried over. An edit is detected by a hash of the profile that ignores the response's `generated_at` stamp.
- **Output**: RabbitMQ `telemetry.ingest`, with W3C traceparent. HTTP ingest is for development only.
- **Rate**: with `--dashboard` (as in Docker), 1 reading per second per home. Without it, 1 per 60 s.
- **Device commands**: read from `simulator.device.commands`; a command overrides that device's power until it ends. Each one is acknowledged on routing key `device.result` (applied, rejected or failed, with a reason; section 4.4). Acknowledgements that cannot be sent are kept (up to 500) and retried on the next tick.
- **Scenarios**: 20, such as monsoon storm, heatwave, power cut, load shedding, dusty panels and EV-heavy use. `auto` picks one per day by season. Each reading carries the scenario as a label.
- **Debug dashboard**: http://127.0.0.1:8765. It is not the product UI.

---

## 12. Backend API map

| Prefix | Routes (summary) |
|---|---|
| `/auth` | signup, login, refresh, logout; `me` GET/PATCH/DELETE, `me/password`, `me/export`; password reset; email verification; `me/email-preferences`; `me/notification-preferences`; `email/unsubscribe`; `google/login`, `google/callback`, `google/link-confirm` |
| `/onboarding` | `homes` (list/add/primary), `system`, `battery`, `grid`, `appliances`, `complete`, `status`, `summary` |
| `/energy` | `ingest` (dev), `onboarding-profiles`; `me/{homes,live,daily,daily-range,hourly,history,profile,context,forecast,what-if}`; `{hid}/…`; WS `/ws/energy` |
| `/v2/assistant` | `{hid or me}/ask[/stream]`; `conversations` (+messages, export, delete, feedback, settings); `memory`; `recommendations` (+history, seen, snooze, dismiss, acted); `reports` (+html, text); `automations` (+approve, pause, resume, reject, propose-action); `automation-settings`; `admin/{platform,stats,flags,users/{id}/tier}` |
| `/assistant` | `notifications` (+summary, read-all, scan, read); `actions` (list, get, propose, confirm, reject, cancel); v1 `ask`, `status`; legacy `automations`, `me/recommendations`; WS `/ws/notifications` |
| `/knowledge` | `documents` (upload, list, file, delete); `admin/documents` (+review, rollback) |
| billing | `GET /bills/{id}/check`, `POST /energy/me/what-if`, `GET /energy/me/net-metering`, `GET /tariffs/presets` |
| other | `POST /support/contact`, `/health`, `/ready`, `/metrics`, `/ui/*` (dev probes) |

Errors use one shape: `{"success": false, "error": {"code", "message"}}`. Interactive docs are at http://127.0.0.1:8000/docs.

---

## 13. Observability

- **Metrics**:
  - The API exposes `/metrics`. Workers expose port 9100 inside the network.
  - Prometheus (profile `observability`) scrapes the API and every worker except `action-maintenance` (which serves no metrics), including alert-worker, email-worker and reporter-scheduler.
  - Alert rules cover API down, latency, grounding failures, budgets, token-spend spikes, ingest lag, ambient job failures and outbox backlog. There is no Alertmanager, so the alerts show only in Prometheus.
- **Tracing**: OpenTelemetry (off by default; no collector in compose). The trace context follows a reading from the simulator through RabbitMQ to the workers. LangSmith tracing is optional for the LLM calls.
- **Logs**: stdout, as text or JSON, with a request id. Docker rotates them at 10 MB × 3.

---

## 14. Repository layout

```
backend/
  main.py                    FastAPI entry (re-exports app.main:app)
  app/
    main.py                  app factory, middleware, routers, startup
    core/                    config, DB, security, rate limit, metrics, telemetry
    models/                  auth tables
    modules/
      auth/ onboarding/ energy/ billing/ knowledge/ mail/ support/
      assistant/             v1 assistant + shared domain, tools, prompts, notifications, ops (alerts)
    agents_platform/         v2 Suryaa: api/, orchestration/, agents/, guardrails/, budgets/, registry/,
                             memory_store/, history/, cache/, automation/, ambient/{recommender,reporter}/, evals/
    ai/                      LLM gateway and providers, checkpointer, AI settings
    workers/                 ingest, alerts, automation, recommender, reporter, device_commands, judge_sampler
  alembic/                   migrations
  tests/                     ~3800 pytest tests (SQLite in memory; opt-in Timescale/Redis)
frontend/src/                app/, api/, features/, pages/, layouts/, components/, lib/
simulator/                   engines/, clients/, dashboard/, scenarios.py, main.py
deploy/                      gateway (Traefik), observability (Prometheus/Grafana); k8s/ is empty
scripts/                     dev-up / dev-down / dev-status / dev-url: the local-venv dev stack (section 2)
docs/                        this file, plus topic docs (auth, onboarding, telemetry_ingest, simulator, multi-agent/)
```

---

## 15. Known gaps

| # | Gap | Impact |
|---|---|---|
| 1 | Answer prompt v7 is the default without a real-model judge run (product decision 2026-12-08) | Roll back with `AI_PROMPT_ANSWER_VERSION=2026-10-04.v4` if answers regress |
| 2 | No frontend container or production static hosting; `deploy/k8s/` is empty | Not deployable beyond local dev as-is |
| 3 | Two automation systems: v1 `automation_rules` and v2 `automation_rule_defs` (v2 still mirrors rules into the v1 table via `automation/mapping.py`) | Confusing; the UI uses only v2. Removing v1 needs a data migration |
| 4 | `alembic/env.py` loads only the auth models | `--autogenerate` would miss tables (migrations are hand-written) |
| 5 | No OTel collector or Alertmanager in compose | Traces and alerts have nowhere to go |
| 6 | Grafana default admin password; Prometheus and Grafana unauthenticated | Acceptable only because they are bound to localhost |
| 7 | No Privacy Policy, Terms, About or Security pages (no routes) | Sign-up asks for no terms or privacy consent. The footer's data column has only "Data deletion" (a contact-form topic) |
