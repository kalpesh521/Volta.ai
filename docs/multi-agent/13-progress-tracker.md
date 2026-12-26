# 13 — Progress Tracker

Single place to see what is done, what is in progress and what is next. Update it at the end of each piece of work.
Plan and rationale: [11-roadmap-suggestions.md](./11-roadmap-suggestions.md). Phase 0 details: [12-phase0-implementation.md](./12-phase0-implementation.md). Phase 1 details: [14-phase1-implementation.md](./14-phase1-implementation.md). Phase 2 details and the Phase 1 wrap-up: [15-phase2-implementation.md](./15-phase2-implementation.md). Phase 3 and 4 work done so far: [16-phase3-implementation.md](./16-phase3-implementation.md) (judge and prompt v6) and [18-phase3-4-build-notes.md](./18-phase3-4-build-notes.md) (everything else). Phase 5 operations (`17-phase5-operations.md`) was **never written**: the agent was stopped first (see 1b).

Legend: ✅ done · 🟡 partly done · ⬜ not started

_Last updated: 2026-11-21 (the stopped agents' work reviewed and fixed; then section B: gateway, ingest load test and flake, leader lease, compound dataset, shared thresholds, registry prompt, pinned structured output; section C prepared as a runbook and two new offline harnesses; real-model evals still pending on purpose)_

## 1. Overview

| Phase | Goal | Status | Progress |
|---|---|---|---|
| 0 | Production hardening | ✅ Done | 9 / 9 items |
| 1 | Supervisor + first specialist agents | ✅ Done (real-model answer quality still to be judged, see 3) | 6 / 6 |
| 2 | Guardrails and platform in Python | ✅ Done | 5 / 5 |
| 3 | Carry-over gate (judge, v2 switch, ingest safety, retrieval, multilingual) + planning agents (forecast, optimizer, bill & tariff) | 🟡 All built; 3.7 is built and reviewed but v1 is not retired; four items are partly done and wait on you or on real-model evals (3.5, 3.6, 3.7, 3.9) | 9 done, 5 partly (3.5, 3.6, 3.7, 3.9, 3.10) (of 14) |
| 4 | Automation and ambient agents | 🟡 All six items are built: rule engine, storage, API, worker, outbox, Monitor, Automation Rule agent, Recommender, Reporter, checkpoint measurement. Open: confirming the durability default (4.6a, now `exit`), provider batch API and UI (4.4a, 4.4g), and every real-model check (Y12) | 6 done (4.1 to 4.6) plus 4.7 email, with limits 4.4a to 4.4i, 4.7a to 4.7k and decision 4.6a open |
| 5 | Scale and operate | 🟡 5.1, 5.2, 5.5 verified; the gateway was started and tested for real on 2026-11-21 (16 opt-in tests); the ingest flake was explained and a load test added. 5.4 and 5.6 were built by the stopped agents and reviewed on 2026-11-21 (nothing ran on a real model; the red-team found guard gaps 5.4f to 5.4i). documented in [17](./17-phase5-operations.md) and [18 §13](./18-phase3-4-build-notes.md) | 5.1, 5.2, 5.3, 5.5 verified; 5.4, 5.6 built and reviewed; 2 conditional |

Stack decision (2026-11-09): everything in **Python / FastAPI / LangGraph**. Go is a future option only, triggered by measurements
([11 §3](./11-roadmap-suggestions.md)).

Test status: **full suite, 2026-11-21, on the final tree: 3,238 passed, 9 xfailed, 0 failed, 0 skipped (12 minutes; every opt-in on: Redis, a scratch Postgres, RabbitMQ, a scratch TimescaleDB and the live gateway). The 9 xfails are the 7 documented compound-routing gaps (3.10a, 3.10b) and the 2 known-open gateway streaming tests (5.3c)**. Run with every opt-in switched on: `TEST_REDIS_URL`, a scratch `TEST_POSTGRES_URL`, `TEST_RABBITMQ_URL`, a scratch `TEST_TIMESCALE_URL` and `TEST_GATEWAY=1` (a throwaway Traefik container). The 2026-11-15 figures (2,162 passed) were from an earlier tree. The simulator suite is separate and was not re-run. Trajectory evals: **250 / 250 cases, 287 / 287 turns** (87 compound), 90 % routed without the router model. Migrations 0001 to 0007 (`202611140001` to `202611150003`): single head; `202611150003` was upgraded from empty, downgraded one step and re-applied on scratch Postgres.

After the email work (item 4.7, [22](./22-email.md)), 2026-11-21: **3,358 passed, 49 skipped, 7 xfailed, 0 failed** (12 min 50 s, run with `TEST_REDIS_URL` only, so the opt-in Postgres, RabbitMQ, Timescale and gateway tests were skipped; the 7 xfails are the compound-routing gaps). 180 of those tests are the email suite (providers, templates, queue and worker, account emails, alert and rule emails, report emails, setup). **31 of 31 mutation checks caught.** A real Celery worker on RabbitMQ delivered messages through the console provider; migration `202611210001` was round-tripped on a scratch Postgres database. **No real email provider has been called (Y20).**

## 1b. Session handoff (read this first when you resume)

> **Since 2026-12-26 the whole-project status lives in [../PROJECT_TRACKER.md](../PROJECT_TRACKER.md).** This file keeps the detailed history of the AI assistant phases; the handoff below is as of 2026-11-21.

**State at the end of the 2026-11-21 sessions.** Everything is committed up to `95733e7`; **two rounds of work are in the working tree and not committed** (commit before anything new): (1) the review of what the stopped agents built (section A of your list), and (2) section B (no real model) plus the preparation of section C. Real-model evals have still not been run; **no real model was called**, as agreed ("prep only, no calls").

**Section A, reviewed and fixed** ([18 §12 and §13](./18-phase3-4-build-notes.md)): history and partial answers, plans and budgets, online judge and canary, red-team, erasure, push, preflight, `set_level`, "acted". Found and fixed: a committed failing test, the `set_level` mis-parse of "charge the EV to 80 %", a racy judge call cap, missing rate limits on history export and deletes, 15 settings missing from `.env.example`; the red-team gained 41 tests and measured four guard gaps (5.4f to 5.4i).

**Section B, done** ([18 §14](./18-phase3-4-build-notes.md), [17](./17-phase5-operations.md)): B1 the structured-output method is pinned per provider; B2 the automation worker elects a leader with a Redis lease (verified with two real processes: one leads, takeover in 3.0 s after a hard kill); B3 the Traefik gateway was started and tested for real (16 opt-in tests); B4 the ingest flake was reproduced (13 in 20) and fixed (0 in 20) and a load test measured about 450 ticks/s per replica; B5 the trajectory set grew to 250 cases with 87 compound ones, and found real **half-answered compound questions** (3.10a to 3.10d, strict-xfail tests); B6 one set of alert thresholds; B8 the drafting prompt is in the registry; B10 confirmed fixed.
**Not done:** B7 (`DELETE /auth/me`) waits on your Y16; B9 (provider batch API) is deliberately deferred (nothing to batch until the model polish is on; OpenRouter has no batch endpoint).

**Model routing and the semantic cache, prepared (no real calls)** ([20](./20-model-routing.md), [21](./21-semantic-cache.md)): both are **off by default**, built by sub-agents, then re-verified here by the full suite above. Routing: a tier policy (`fast`/`standard`/`strong` by role, plan, complexity, regeneration and remaining budget), a per-model circuit breaker, observability and an offline replay (65 mutation checks, limits MR1 to MR14). Semantic cache: knowledge-only answers, always scoped to the asking user, keyed by the evidence fingerprint so a document change invalidates it, 59 of 64 mutants caught first and all non-equivalent survivors fixed (limits SC1 to SC10). Real-model testing of both is in their docs and was not done.

**Section C, prepared** ([19](./19-real-model-runbook.md)): exact commands and call counts for every real-model evaluation, and two new offline harnesses (C3 grey-zone classifier, C4 rule drafting) with dry-run by default and a hard cap. The smallest worthwhile slice is about 78 calls and needs no judge model (ping, C3, C4, smoke); the judge items (82 to 246 calls each) wait on Y9 and Y8.

**Next steps, in this order.**

1. **Your decisions** (they unblock work): Y16 (then B7), Y7, Y10, Y15, Y17; and for the real-model work Y6/Y12 (budget), Y9 (judge model), Y8 (labels), Y2 (embedding model).
2. **Rebuild your API container** (Y18): `volta-api-1` is from 2026-11-09 and has no `/v2/assistant` routes.
3. **Real-model work** from [19](./19-real-model-runbook.md), only with your permission and the caps.
4. **Compound gaps 3.10a to 3.10d** and the **red-team guard gaps 5.4f to 5.4i**: guard and routing improvements, each to be judged against the evals; move the strict-xfail cases into the dataset and raise `AI_REDTEAM_FLOORS` as each lands.
5. Build the two missing harnesses when their inputs exist: retrieval quality (needs labelled queries and Y2) and the forecast-interval check (needs real data).

**Things that will surprise you.**

* Real-model evals are **pending on purpose**. Nothing in these sessions called a real model. Every test uses a fake one.
* `AI_HISTORY_STORE_ANSWERS`, `AI_JUDGE_SAMPLE_RATE`, `AI_CANARY_FRACTION` and the push webhook are all **off by default**; the judge worker spends real money when switched on.
* `AI_SUPERVISOR_DURABILITY` now defaults to `exit` (set by an agent, not by you: Y15).
* More than one `automation-worker` may now run (a Redis lease picks the leader), but only with `AI_PLATFORM_STORE=redis`; with the memory store keep one.
* `AI_LLM_STRUCTURED_OUTPUT_METHOD` is empty (each provider's pinned method). Set `function_calling` if a routed OpenRouter model rejects `json_schema`.
* `tests/conftest.py` switches the outbox **off** for every test by default; `test_device_outbox.py` switches it on for itself. In production the outbox is on.
* Planning intents (`forecast`, `optimize`, `bill_estimate`) are a **separate enum** used only by v2. `AI_PLUS_ONLY_AGENTS` defaults to `optimizer`; which users are Plus is still your decision (Y7).
* The shipped tariff tables are **illustrative and marked unverified** (Y11). Open-Meteo weather for the Forecast agent is **off by default**.
* The opt-in test files (`test_gateway_live.py`, the ingest tests) clean up after themselves and use private names; the load test refuses any database without "scratch" or "loadtest" in its name.
* The machine this runs on is slow when other things are running (the full suite took 9 to 15 minutes). Give each background agent its own scratch directory. The Bash tool refuses commands containing `rm -rf`: use the file tools.
* Scratch databases on the dev servers: Postgres `volta_scratch` (yours, untouched) and `volta_scratch_p6` (an agent's, left); Timescale `volta_scratch_p5_ts` and `volta_scratch_p7` (agents', left). The ones made for these sessions were dropped.
* The password-reset flow still `print`s the reset token (`modules/auth/service.py`): fine for the stub, not for production. Outside these reviews' scope.


### Your actions (not agent work)

Things only you can do. Everything else in this file is planned for an agent in a numbered item.

| # | Action | Needed before |
|---|---|---|
| Y1 | Rotate the database password that is still in git history | Any shared or production use |
| Y2 | Choose a real embedding model, add its key, then run `python -m app.modules.knowledge.reembed` | Item 3.9 (retrieval quality can only be judged with real embeddings) |
| Y3 | Run the CI workflow once on GitHub and fix anything that differs from local | Phase 3 start |
| Y4 | Apply migration `202611120001` (`users.plan_tier`) to your dev database (compose's `migrate` job does it) | Running v2 on that database |
| Y5 | In every real deployment set `AI_PLATFORM_STORE=redis`, `AI_PII_VAULT_BACKEND=redis` and a vault key (`AI_PII_VAULT_KEY`) | First production deploy and any second API replica |
| Y6 | Approve a real-model spend for the L3 judge (item 3.5) and the prompt measurements (3.6). The current allowance is 2–3 calls and is already used | Items 3.5, 3.6 |
| Y7 | Decide the product rules for plan tiers: which users are `plus`, and what `free` may not do. The admin endpoint `PUT /v2/assistant/admin/users/{id}/tier` exists and works; the rules it should enforce are yours to set | Item 5.6 rules (the mechanism is built) |
| Y8 | Review the 12 calibration labels in `evals/judge/calibration.jsonl` (written by the code's author, not a human reviewer) and label more answers, up to 100 | Item 3.5: no judge score may decide anything before this |
| Y9 | Choose a judge model stronger than the answer model and set `AI_JUDGE_LLM_PROVIDER`, `AI_JUDGE_LLM_MODEL` and its key | Item 3.5 |
| Y10 | ✅ **Decided 2026-12-12: store answers.** On by default like ChatGPT/Gemini/Claude: masked question and answer, 30 days (`AI_HISTORY_RETENTION_DAYS`, never longer than the conversation retention), per-user "Save my Suryaa chats" switch in Settings > Privacy & data (`users.assistant_history_enabled`, migration `2026121201`, `GET/PUT /v2/assistant/conversations/settings`; off stops new saves only), delete one/all, export, erased with the account. Server-wide off switch: `AI_HISTORY_STORE_ANSWERS=false` | Done |
| Y11 | Replace the illustrative tariff tables in `agents/bill_tariff/tariffs/` with official tariff orders for your DISCOMs, mark them `verified: true` | Showing rupee figures as official |
| Y12 | Decide the real-model evaluation budget (calls, model, judge model) when development is finished. You said: ask first, small model, few tokens | Item 3.5, 3.6 |
| Y13 | Apply migrations `202611140001` to `202611140004` to your dev and production databases (compose's `migrate` job does it) | Running the new code |
| Y14 | Start the two new processes where you deploy: `outbox-relay` and `automation-worker` (both are in `docker-compose.yml`). The automation worker can now run more than once (one copy leads through a Redis lease, the rest wait as standbys: failover, not scale-out) but only with `AI_PLATFORM_STORE=redis`. The judge worker (`--profile judge`) is separate and spends real money: do not start it without Y9 | Device commands in production; automation rules running |
| Y15 | Confirm or revert the supervisor's checkpoint durability. It **now defaults to `exit`** (set by the agent, not by you): 13x fewer checkpoint writes, 5.4x fewer stored bytes, measured in [18 §11](./18-phase3-4-build-notes.md). To revert set `AI_SUPERVISOR_DURABILITY=async` | Item 4.6a; any production deploy where storage or write load matters |
| Y16 | Decide whether to add a "delete my account" endpoint. **The erasure is built** (`agents_platform/erasure.py`, called by `AuthService.delete_account`, 13 tests): it erases memory, recommendations, reports, automation rules, notifications, conversations and stored history, checkpoints, queued commands, proposals, private documents and files, and the homes. Kept on purpose: the device-command audit trail. Out of reach: telemetry in TimescaleDB and the Redis snapshot (they expire). Wiring `DELETE /auth/me` is item B7 | Any real user-data erasure promise |
| Y17 | Decide whether recommendations and reports need a screen or a push notification (today API only), and whether reports should be exported as PDF (reports are emailed now, 4.7) | Showing 4.4 output to users |
| Y19 | Decide whether an unverified email address may use the product. Verification emails and the confirm endpoint exist ([22](./22-email.md)); nothing enforces them | Item 4.7e |
| Y20 | Choose the email provider (Resend or SendGrid, see [22 §3](./22-email.md)), verify your sending domain with it (SPF, DKIM), put the send-only API key in `backend/.env`, set `EMAIL_FROM`, `FRONTEND_URL` and `API_PUBLIC_URL`, then run `python -m app.modules.mail send-test --to you@yourdomain.com`. **No real provider has been called yet** | Any real email, and item 4.7j |
| Y21 | The frontend needs two pages for the emailed links: `/reset-password?token=...` and `/verify-email?token=...`, each calling the matching `confirm` endpoint | Password reset and verification working end to end (4.7i) |
| Y18 | Rebuild your API container: `volta-api-1` was built on 2026-11-09 and has **no `/v2/assistant` routes** (a request returns 404 from the API itself), so nothing in v2 can be tried against it, including the gateway's streaming route and the parity run. `docker compose up -d --build api` (recreates the container, so it was not done for you) | Any live use of v2, the parity run, the real-model smoke run against a live API |

---

## 2. Phase 0 — Production hardening ✅

Completed 2026-11-09. Committed in `8b72e13`.

| # | Functionality delivered | Key files | Verified by |
|---|---|---|---|
| 0.1 | ✅ **Durable LangGraph checkpoints** in Postgres (own schema, own pool). Memory saver kept for dev and tests. Production refuses to start without Postgres. `/ready` reports checkpointer health | `app/ai/checkpointer.py`, `app/main.py` | Pause, restart, resume on real Postgres |
| 0.2 | ✅ **Confirmation lifecycle** for device actions: 2-minute deadline, atomic single-use claim, replay blocked even if the DB row rolled back, `expired` status, hourly sweep that expires proposals and prunes checkpoints | `actions/service.py`, `actions/maintenance.py`, migration `202611090001` | 10 tests, including a mutation check of the replay guard |
| 0.3 | ✅ **Redis-backed rate limiting**, per user (token) else per IP, falls back to in-process counters if Redis is down | `app/core/rate_limit.py` | Shared counters across two limiters on real Redis; real process returned `401 ×5` then `429` |
| 0.4 | ✅ **Request and trace correlation**: `X-Request-ID` on every request and log line, JSON log option, OTLP tracing (off by default), `traceparent` and request id carried through RabbitMQ to the ingest and device workers | `request_context.py`, `logging_config.py`, `telemetry.py`, workers | 25 tests, including parent/child trace linkage |
| 0.5 | ✅ **Prometheus metrics** at `/metrics` and per worker: ingest messages, effective lag, assistant paths, LLM tokens, grounding results, proposals, WebSocket sessions, process CPU and memory | `app/core/metrics.py` | Real process served `200 text/plain`; gauge tests |
| 0.6 | ✅ **Numeric grounding guard** (`ground` node): every number in an LLM answer must trace to the facts. Modes `enforce`, `observe`, `off`. `meta.grounding` in the API response | `domain/grounding.py`, `graph/nodes.py` | 27 tests across the checker and all three modes |
| 0.7 | ✅ **Evals as validated JSONL**, per-case runner with JSON report, and a **CI workflow** (single migration head, clean migrate, checkpoint setup, evals, tests, compose validation) | `evals/`, `.github/workflows/backend-ci.yml` | 17 tests; 26/26 routing evals pass |
| 0.8 | ✅ **Retrieval upgrade**: vector index and full-text index actually used, results united then ranked, OpenRouter, Google and OpenAI embedders, `reembed` job, safe fallbacks | `knowledge/retrieval.py`, `repository.py`, `reembed.py`, migration `202611090002` | 7 real-Postgres tests, including a regression for the 400-chunk loss |
| 0.9 | ✅ **Hygiene**: committed credentials removed from `.env.example`; compose now wires Postgres checkpoints, Redis limits, metrics and a maintenance loop; requirements pinned | `.env.example`, `docker-compose.yml`, `requirements.txt` | `docker compose config` valid; dry-run install has no conflicts |

### Extra fixes found while building

| Fix | Why |
|---|---|
| ✅ JWT clock-skew leeway (10 s, `JWT_LEEWAY_SECONDS`) | This WSL2 clock steps back about 0.9 s every ~30 s. Tokens were rejected as "issued in the future" in roughly half of full test runs. Four clean runs after the fix |
| ✅ `/metrics` as a plain route | A mounted app redirected `/metrics` to `/metrics/` |
| ✅ Pgvector write path logs failures and uses a savepoint | It silently swallowed every error before |

### Open follow-ups from Phase 0

| Item | Owner | Planned in |
|---|---|---|
| 🟡 Rotate the password that is still in git history | You | Y1 |
| 🟡 Choose and enable a real embedding model, add its key, run `reembed` | You | Y2 |
| 🟡 Run the new CI workflow once on GitHub and fix anything that differs from local | You | Y3 |
| ✅ Grounding failure falls back without a retry (done for v2 in Phase 1; v1 still has no retry) | Agent | Phase 1 |
| ⬜ Device command is published before the DB commit (outbox needed) | Agent | 4.3, 4.5 |
| ⬜ Simulator does not send `traceparent` | Agent | 5.5 |
| ⬜ Vector column is 256 wide; `hnsw.iterative_scan` not set; true BM25/RRF fusion | Agent | 3.9 |

---

## 3. Phase 1 — Supervisor + first specialists ✅

Done 2026-11-11. The `actions/` relocation and the real-model parity check closed on 2026-11-12. Design: [02](./02-agent-catalog.md), [03](./03-langgraph-design.md). Details: [14](./14-phase1-implementation.md), wrap-up in [15 §9](./15-phase2-implementation.md).

| # | Functionality delivered | Key files | Verified by |
|---|---|---|---|
| 1.1 | ✅ **Supervisor graph**: classify → plan → parallel dispatch with `Send` → `join(defer=True)` → one synthesizer → output gate → finalize. Per-agent deadlines and failure isolation; a whole-request deadline; per-turn state reset | `agents_platform/orchestration/` | 28 graph tests incl. a timed parallelism check; mutation checks on the reset and the output gate |
| 1.2 | ✅ **Energy Insight agent**: the v1 tools, analytics, freshness and projection, returning facts. Never calls the model | `agents/energy_insight.py`, `agents/insight_engine.py` | Agent tests; v1/v2 parity over HTTP on 5 question types |
| 1.3 | ✅ **Knowledge agent**: Phase 0 retrieval, passages as citations, deterministic "not in your documents" on a gap | `agents/knowledge.py` | Gap parity with v1; a compound question with a real uploaded manual |
| 1.4 | ✅ **Device Action agent** as an exclusive route over the unchanged `ActionService`: proposes, never sends. `assistant/actions/` now lives at `agents/device_action/` (moved 2026-11-12) | `agents/device_action/` | Propose → confirm → queued over HTTP; nothing published on ask; refused when control is off; mutation check on exclusivity. The move: the action graph's state is plain JSON so no checkpoint embeds a module path; all 55 action and supervisor tests passed unchanged |
| 1.5 | ✅ **Trajectory evals** (42 cases, 56 turns: route, agents, node path, model calls) wired into CI. ✅ **SSE streaming** with `status` and `final` events. Tokens are not streamed (by design, see 14 §3.8) | `agents_platform/evals/`, `api/router.py`, `backend-ci.yml` | 55 eval tests; mutation checks drop the gate or break exclusivity and fail 29 and 8 cases |
| 1.6 | ✅ **Thread memory** (follow-ups inherit the topic; server-issued, owner-checked conversation ids; retention sweep) and ✅ **one regeneration** when grounding fails | `memory.py`, `conversations.py`, `maintenance.py`, migration `202611110001` | Real Postgres: a follow-up works after a restart; retention deletes checkpoints; mutation check on the regeneration cap |

### Extra work found while building

| Item | Why |
|---|---|
| ✅ Shared v1/v2 logic extracted (`domain/finalize.py`, `graph/routing.py`, `fallback_note`) | One implementation of data-time stamping, stale-data caution, citations, confidence and routing. All 179 v1 assistant tests passed unchanged |
| ✅ Streaming opens its own database scope | With this FastAPI version `get_db` commits and closes before a streamed body runs, so a proposal written during a stream would be lost |
| ✅ A name-a-new-subject rule for follow-ups | "and the grid?" would otherwise silently continue the battery topic |
| ✅ Document search uses the follow-up-aware question | Retrieval on a bare "why?" finds nothing |

### Open follow-ups from Phase 1

| Item | Owner | Planned in |
|---|---|---|
| ✅ Move `assistant/actions/` under `agents_platform/agents/device_action/` | Agent | Done 2026-11-12 |
| 🟡 Prove v2 at parity with a **real model**, then switch the frontend. Done as far as 2 real calls allow: structure identical, and a permanent test shows v1 and v2 send the model a byte-identical prompt. **Answer quality across many questions needs the L3 judge, which does not exist yet; the frontend has not been switched** | Agent + You | 3.5, then 3.7 (Y6) |
| 🟡 Grow the multi-agent dataset toward 80 compound cases. 42 → 62 cases (the 20 new ones are guard cases); compound cases are still 6 | Agent | 3.10 |
| ⬜ Mixed "explain and do": explain first, then offer the action | Agent | 3.11 |
| ✅ Serialise concurrent questions in one conversation (a lease lock, `409 conversation_busy`) | Agent | Done 2026-11-12 |
| ✅ Conversation history endpoint and partial results on the whole-request deadline: built, reviewed 2026-11-21 ([18 §12](./18-phase3-4-build-notes.md)); history is off until Y10 | Agent | 3.7 |
| ⬜ Measure checkpoint write volume per question | Agent | 4.6 |
| ⬜ Follow-up detection is English-only rules; the router model is not given conversation history | Agent | 3.12 |
| ⬜ No `RetryPolicy` on agent nodes | Agent | 3.14 |
| ⬜ Answer text is not streamed token by token (by design) | Agent | 5.7, only if a plain-text mode is added |
| ⬜ v1 grounding failure still falls back without a retry | Agent | Closed by 3.7 (v1 is retired) |
| 🟡 Run the CI workflow on GitHub once more (it now also runs the trajectory evals) | You | Y3 |

## 4. Phase 2 — Guardrails and platform in Python ✅

Done 2026-11-12. Design: [04](./04-guardrails-gates-masking.md). Details: [15](./15-phase2-implementation.md).

| # | Functionality delivered | Key files | Verified by |
|---|---|---|---|
| 2.1 | ✅ **Input guard** (G1): Unicode normalisation, injection score with narrow patterns, strong attempts refused, grey inputs treated as untrusted (no router model, no device action) or decided by an optional small model that can only narrow, never widen. Refused injections count toward a progressive cool-down | `guardrails/input_guard.py`, `injection.py`, `normalize.py`, `classifier.py`, `abuse.py`, `orchestration/nodes.py` (`input_guard`) | 12 attacks and 11 legitimate questions in a unit list; 20 new trajectory cases; HTTP: cool-down per user with `Retry-After`; mutation checks on the router gating, a failed classifier and the strike count |
| 2.2 | ✅ **PII masking with a vault** (G1, G8 #6): 12 classes with Luhn, Verhoeff and format validators; masked classes become tokens, card, bank, UPI and secrets refuse the message and are never stored; the output is scanned and only classes the user may be shown are restored. AES-256-GCM Redis vault, in-process vault by default | `guardrails/pii/` | 60 tests incl. a real Redis vault (ciphertext at rest, tamper binding, wrong key, fail-open); HTTP test reads the **stored checkpoint and the captured logs** and finds no raw value |
| 2.3 | ✅ **Token budgets** (G3): daily tokens per user by plan tier in Redis, checked in a dependency, debited with what the answer used; spent budget degrades to a verified answer without the model or returns `429`. New `users.plan_tier` column | `budgets/`, `api/admission.py`, migration `202611120001` | Memory and real-Redis stores under identical assertions; HTTP tests for charge, degrade, reject, tiers, per-user, stream |
| 2.4 | ✅ **Policy checks** (G5, G8 #5): each agent is handed only its tools; a model answer claiming to have switched a device, or giving unsafe electrical advice, is replaced by the verified answer without a retry. Action × device stays in `safety.py` (G6) | `guardrails/policy.py`, `guardrails/output_guard.py` | Planner/policy invariant over every intent; wording that must pass; mutation checks on the filter and the gate |
| 2.5 | ✅ **Registry and kill switches**: prompt versions chosen by config (v5 registered, v4 the default), a model per role, flags `ai.llm.enabled` and `ai.agent.<name>.enabled` flippable at runtime by an admin, closed set of names, everything validated at startup | `registry/`, `api/admin.py`, `ai/llm/gated.py`, `platform.py` | Override beats baseline in both directions; shared through real Redis; typo stops startup; admin-only over HTTP |
| — | ✅ **Conversation lock**: one question at a time per conversation (Phase 1 follow-up) | `locks.py` | Memory and real-Redis parity; lease expiry; holder-only release; released after success and failure |

### Extra work found while building

| Item | Why |
|---|---|
| ✅ Parity harness with a **hard, tested cap on real model calls** | The only thing allowed to spend money needed a guarantee, not a promise. Mutation checks on the cap and the charging |
| ✅ Free, permanent test that v1 and v2 send a byte-identical prompt | A real-model run showed different wording; this proved it was sampling and not v2. Only the data's age in seconds is normalised |
| ✅ Tool map: asking whether a tool exists no longer counts as calling it | Found by a test: `in` raised a denial |
| ✅ Budget switched on by one settings object only (admission) | Found while testing: two objects could disagree |
| ✅ `db_scope` test fixture moved to `conftest.py` | A new test once reached the real dev database through the streaming path because it forgot the fixture |

### Open follow-ups from Phase 2

| Item | Owner | Planned in |
|---|---|---|
| ⬜ **Switch the frontend to v2.** v1 has no guard, masking, budget or kill switch | Agent + You | 3.7 |
| ⬜ Build the **L3 judge** (doc 05) and measure answer quality on a real model across many questions. Also measure prompt v5 and the grey-zone classifier | Agent + You | 3.5 (Y6) |
| ⬜ A new answer-prompt version so the first field always answers the question (seen in the real-model run), measured before it is the default | Agent | 3.6 |
| ⬜ Mask and scan documents at ingest (store a risk score per chunk, quarantine instruction-like text). Today only the output is scanned | Agent | 3.8 |
| ✅ An endpoint to change a user's plan tier and a per-tenant monthly budget: built, reviewed 2026-11-21 ([18 §13.1](./18-phase3-4-build-notes.md)). The plan rules are still Y7 | Agent | 5.6 (Y7) |
| 🟡 Set `AI_PLATFORM_STORE=redis` and a vault key in the real deployment. Compose already does for the shared store | You | Y5 |
| ⬜ Hinglish and Hindi guard patterns; leetspeak; NER for names and addresses | Agent | 3.12 |
| ✅ Budget burst can overshoot by a few requests' tokens: reservation-based budgeting built; the remaining bound is `limit - 1 + R` (one request's reservation), tested | Agent | 5.6 |
| ⬜ Policy is Python data, not OPA | Agent | 5.8, only if its trigger fires |
| ⬜ With the memory store a flag change, cool-down or lock reaches one process only | You + Agent | Y5, and 5.2 (several workers per pod) |

## 5. Phase 3 — Carry-over gate, then planning agents 🟡

Design: [02 §5](./02-agent-catalog.md). Test counts below are the files' own counts, measured when each item was finished.

### Carry-over gate (from Phases 0–2)

| # | Item | Status |
|---|---|---|
| 3.5 | **L3 judge** (doc 05): `agents_platform/evals/judge/`. 15 frozen cases, 6-criterion rubric, deterministic checks, scoring, pairwise A/B with position swap, calibration (Cohen's kappa), baseline gate, hard call cap. 72 tests, 17 mutation checks. **Never run on a real model. Calibration is 12 author-labelled answers of 100** ([16](./16-phase3-implementation.md)). Needs Y6, Y8, Y9, Y12 | 🟡 Built, evals pending |
| 3.6 | **Answer prompt v6** (the first field answers the question). Registered beside v4 and v5, pinned as v5 plus one rule. v4 stays the default until `judge ab` shows v6 wins | 🟡 Built, evals pending |
| 3.7 | **Switch the dashboard to v2, history endpoint, partial results on the deadline, then retire v1.** ✅ **History** (`agents_platform/history/`, `api/history.py`, migration `202611150003`): five owner-scoped endpoints, masked, retention sweep, hard delete with checkpoints, export; **off by default** (Y10). ✅ **Partial answers** at the deadline (`orchestration/partial.py`). ✅ `frontend/public/energy-console.html` uses v2 (not exercised in a browser in the review). Reviewed 2026-11-21: 27 + 28 + 5 tests, 2 + 3 on Postgres, 23 mutation checks ([18 §12](./18-phase3-4-build-notes.md)). **Open:** retiring v1 `/assistant` waits for the real-model evals (3.5); limits 3.7a to 3.7d | 🟡 Built and reviewed, v1 not retired |
| 3.8 | ✅ **Ingest-side safety for documents.** Chunks are masked before embedding and storage (`[hidden phone number]`; consumer and meter numbers kept), scored with the injection patterns, quarantined at or above the block score (stored for review, never retrieved), a document of only instructions is refused, and v5/v6 wrap excerpts in `<untrusted_document>` with angle brackets neutralised. Migration `202611140001`. 20 tests + 1 on real Postgres | ✅ |
| 3.9 | **Retrieval upgrade.** ✅ Real BM25 + Reciprocal Rank Fusion replace the weighted overlap; ✅ `hnsw.iterative_scan` and `ef_search` applied per transaction (skipped quietly on pgvector older than 0.8); ✅ `reembed --resize-vector` resizes the pgvector column. 23 unit tests, 5 on real Postgres. **Still open: choose a real embedding model and run it (Y2); retrieval quality is unmeasured** | 🟡 |
| 3.10 | **Grow the datasets.** ✅ **Compound cases 13 to 87** (trajectory set 176 to 250 cases, 287 turns, all passing): every pair of 12 clauses, three-clause questions, seven joiners, plan tier, kill switches, a phone number or an injection in one half, router-decided and follow-ups; expectations typed from what each clause means, not recorded from the planner, with a property test and 7 strict-xfail gap tests ([18 §14.4](./18-phase3-4-build-notes.md)). It **found half-answered compound questions** (3.10a to 3.10d). **Still open:** richer judge snapshots; the gaps themselves. Evals pending by decision | 🟡 |
| 3.11 | ✅ **"Explain and do".** A question plus a command is split: the question is answered, the command is *offered* ("send it on its own and I will ask you to confirm"). Device Action stays exclusive; nothing is proposed or sent. The head must be a question (an assertion before a command stays a device request); a pronoun command ("turn it on") is not split. 21 tests, 6 trajectory cases | ✅ |
| 3.12 | ✅ **Multilingual and obfuscation.** Hinglish, Hindi and Marathi injection patterns, leetspeak folded in a scoring view (units and codes untouched), Hindi follow-up openers, the router model gets the last two earlier questions, and cue-based masking of names and addresses. Rule-based, not a model: see limits in 18. 69 new tests | ✅ (rule-based) |
| 3.14 | ✅ **Retry for slow agents.** Bounded retry for `TransientAgentError` inside the agent's single deadline; Device Action is never retried. LangGraph's own `RetryPolicy` does not fit (the node swallows exceptions) | ✅ |

### Planning agents

| # | Item | Status |
|---|---|---|
| 3.1 | ✅ **Forecast agent.** Engine: clear-sky physics, a clamped performance-ratio calibration from history, hourly load profile, p10/p50/p90 intervals, persistence or Open-Meteo weather with fallback. Agent reads through an authorised data port. 52 + 16 tests, 23 mutation checks | ✅ |
| 3.2 | ✅ **Optimizer agent.** Engine: exact convex DP for the battery, coordinate descent for appliances, an **independent verifier** that must find zero violations or the plan is not returned. Prices come from the tariff engine by finite difference. 62 + 24 tests, 13 mutation checks | ✅ |
| 3.3 | ✅ **Bill & Tariff agent.** Versioned tariff tables (illustrative, `verified: false`), itemised calculator (Decimal), what-if simulator. Usage is estimated from the user's stated bill. 84 + 28 tests, 17 mutation checks | ✅ |
| 3.4 | **Long-term memory store and "What Suryaa remembers" page.** ✅ Built and ✅ wired in: consent-first (explicit "remember that ..." or the API only), masked, injection-screened, capped, deduped, hard delete, export, per-home scope; `frontend/public/suryaa-memory.html`, migration `202611140002`. Wiring ([18 §10](./18-phase3-4-build-notes.md)): (1) `remember` is a command intent detected before routing, answered by the exclusive Memory agent with no model call, refused for a grey-zone input; (2) memory is read before the graph into the runtime context (never state, never checkpointed), shown fenced and id-free to a model-written answer only, the output gate checks the same facts, `mark_used` after a model answer; gated by `AI_MEMORY_READ_ENABLED` and the flag `ai.memory.read.enabled`; (3) the "user data, not instructions" rule is a prompt field note present only with memory (no pinned version edited); (4) `/ui/memory`; (5) `purge_expired` in the maintenance sweep; (6) `AuthService.delete_account` erases memory (no account-deletion endpoint exists, so only the seam was added). 111 store tests + 55 wiring tests, 12 + 15 mutation checks. **Open:** a "delete my account" endpoint and the other per-user stores it must erase; the page was not driven in a browser | ✅ (account-deletion endpoint open) |
| 3.13 | ✅ **Plan-tier rules for agents**, as configuration: `AI_PLUS_ONLY_AGENTS` (default `optimizer`) and `AI_PLUS_ONLY_WHAT_IF`. A free user gets fixed wording and the agent never runs; an unknown tier is `free`. Values wait on Y7 | ✅ |

## 6. Phase 4 — Automation and ambient 🟡

| # | Item | Status |
|---|---|---|
| 4.1 | ✅ **Rule engine, storage and execution.** DSL with a closed vocabulary and validator, three-valued logic, edge-triggered evaluation (hysteresis, cooldown, daily cap), dry run, fingerprint. Stored in `automation_rule_defs` (migration `202611140004`), lifecycle `pending_approval` to `active` to `paused`; approval binds to the fingerprint the user saw; the executor re-checks it before every run and pauses a rule that no longer matches. HTTP API under `/v2/assistant/automations`. A rule only ever **notifies or suggests**: it never creates a command or an outbox row. 355 engine + 27 service + 8 API + 8 worker tests | ✅ |
| 4.2 | **Automation Rule agent** ✅ ([18 §10](./18-phase3-4-build-notes.md)): `agents/automation_rule/`; a command intent (`create a rule`, `notify me when ...`, `whenever ..., ...`, Hinglish forms) runs the agent alone. One structured model call translates language to the rule DSL (closed vocabulary built from `metric_catalog()`, `TEMPLATES` and the home's devices); `validate_rule` with `to_dicts()` fed back for at most `AI_AUTOMATION_AGENT_MAX_REPAIRS` (default 2) repairs; an invented or unavailable metric is refused honestly, never repaired into another; dry run on the home's history; stored by `AutomationService.propose` as `pending_approval` with the same fingerprint binding as the API; the reply is built from engine output by code, the model writes no user-facing text. It holds no reference to approval, the action workflow or the outbox. Plan tier: none by default (configurable through `AI_PLUS_ONLY_AGENTS`). 76 tests, 8 mutation checks, 8 trajectory cases (trajectory evals now 95 / 95 cases). **Open:** drafting quality on a real model is unmeasured (needs the capped harness); the drafting prompt is not in the prompt registry | ✅ (real-model quality unmeasured) |
| 4.3 | ✅ **Command executor with an outbox.** `device_command_outbox` (unique `command_id` as the idempotency key), `OutboxRelay` (retries with growing pause, dead after N attempts, kill switch checked at delivery, stale commands dropped, corrupt rows marked dead), a written proposal state machine, an idempotent consumer, `outbox-relay` process. Proven on real Postgres that two relays never take the same row. 23 tests + 2 on Postgres. Migration `202611140003` | ✅ |
| 4.4 | **Monitor, Recommender, Reporter.** ✅ Monitor = the automation worker (`app/workers/automation.py`). ✅ **Recommender** (daily, at most 3 ranked, deduped, tier-gated, `unverified` flag) and ✅ **Reporter** (weekly/monthly, escaped HTML, idempotent per period) as batch workers in `agents_platform/ambient/` with APIs under `/v2/assistant/recommendations` and `/reports`, migrations `202611150001` and `202611150002`, `ambient` and `reporter` compose services. 166 tests (+2 on Postgres), all 32 planned mutation checks run and caught ([18 §11](./18-phase3-4-build-notes.md)). Numbers come only from engines; the optional model polish is off by default and unmeasured. **Closed on 2026-11-21:** `acted` is set only by a user's confirmed device action or an approved rule (4.4b), erasure and retention are wired (4.4d), push notifications are delivered through a signed webhook ([18 §13](./18-phase3-4-build-notes.md)). **Open:** provider batch API (4.4a), no UI (4.4g), limits 4.4k and 4.4l. 4.4i is closed: the paging test has a 15 s deadline and fails in under 10 s when the guard is removed | ✅ (limits 4.4a, 4.4c, 4.4e to 4.4h, 4.4k, 4.4l) |
| 4.5 | ✅ **Publish-before-commit gap closed.** A confirmed command is a row written in the request's own transaction; the broker is called after the commit. Tested: a rolled-back request leaves no row and nothing on the wire; a broker outage no longer fails the user's confirmation | ✅ |
| 4.6 | **Exit gate.** ✅ `HomeNotification` and the legacy `AutomationRule` moved out of the Device Action package (tables unchanged, no migration). ✅ **Checkpoint volume measured** on real Postgres with the real supervisor graph (synthetic home, fake model): `async` and `sync` about 13 checkpoints and 17.9 KB per question and about 34 KB stored per turn; `exit` 1 checkpoint, 4.8 KB, about 6.3 KB per turn; about 2.4 GB per 1,000 homes per month at 30 questions per home with `async`. Retention stays at 30 days. **Decision for you (4.6a, Y15):** the default is now `exit` (13x fewer writes, 5.4x fewer bytes), set by the agent: confirm or revert with `AI_SUPERVISOR_DURABILITY=async` ([18 §11](./18-phase3-4-build-notes.md)) | ✅ measured, decision open |
| 4.7 | **Email** ([22](./22-email.md)). One package (`app/modules/mail/`), one queue and one Celery worker (`email-worker` in compose) for everything the product emails: ✅ password reset (the token is **no longer printed**; it goes only into the emailed link) and a `password_changed` notice; ✅ welcome and address verification (`users.email_verified_at`, `email_verification_tokens`, `POST /auth/email-verification/request|confirm`, migration `202611210001`; Google users are verified); ✅ critical alerts (low battery, outage, inverter fault), now queued **after** the commit instead of before; ✅ a rule's `"channel": "email"` (rule language, executor, `EmailNotificationChannel`, a critical alert is never emailed twice); ✅ the weekly and monthly report (`ReportEmailer`, per-user opt-out `users.email_reports_enabled`, `PUT /auth/me/email-preferences`, signed one-click unsubscribe with `List-Unsubscribe` headers). Providers: Resend and SendGrid behind one method, a `console` provider for development (refused in production), `python -m app.modules.mail status|send-test`, a preflight row, retries 30/60/120 s, metric `volta_email_deliveries_total`. **Open:** no real provider has been called (Y20, 4.7j); limits 4.7a to 4.7k ([22 §6](./22-email.md)); decisions Y19 to Y21 | ✅ built, 🟡 not yet tried on a real provider |

Known gaps in Phase 4: `set_level` has an executor (the device worker accepts on, off, schedule and a bounded level; the simulator runs it; 4.2b, 4.2c) `push` is delivered through a signed webhook (4.4l) and `email` through the mail worker (4.7); the automation worker can now run more than once (a Redis lease picks the leader: failover, not scale-out; B2a); the `domain/alerts.py` thresholds are now shared constants read by the DSL's built-in rules too (parity test kept).

## 7. Phase 5 — Scale and operate 🟡

| # | Item | Status |
|---|---|---|
| 5.1 | Horizontal ingest workers with batched Timescale writes | ✅ **Verified 2026-11-21 ([17 §2](./17-phase5-operations.md)).** `workers/ingest_batch.py` (ack after commit, per-tick isolation, dead-letter after N attempts, transient errors requeued, SIGTERM drain), `timescale_batch.py`, `queue_lag.py`, `ingest_metrics.py`. **5.1c is explained and closed:** the one unexplained failure was the test cleanup deleting a concurrent run's rows (reproduced 13 in 20, now 0 in 20 on real RabbitMQ and TimescaleDB). **5.1a is measured:** `scripts/ingest_loadtest.py` against real infrastructure: about 450 ticks/s per replica at the default batch of 25 on a busy laptop, 6 times one transaction per tick; a second replica adds about 30 % there. Not measured: a server, the read path |
| 5.2 | Several uvicorn workers per pod; startup guard against the memory store with more than one worker | ✅ **Reviewed and verified 2026-11-15.** `app/serve.py` (multiprocess metrics directory, graceful shutdown), `core/startup_guards.py` (production refuses several workers with per-process state), Dockerfile `CMD`, lifespan guard in `main.py`. `test_worker_topology.py` and `test_shared_state_across_processes.py` pass in the full suite |
| 5.3 | Off-the-shelf gateway (opt-in compose profile) | ✅ **Started and tested for real 2026-11-21 ([17 §4](./17-phase5-operations.md)).** `tests/test_gateway_live.py` (opt-in, `TEST_GATEWAY=1`, 16 tests: 14 pass, the 2 streaming ones are a known-open xfail, 5.3c) runs the shipped `deploy/gateway` files in a throwaway Traefik container: routing and prefix strip, security headers, TLS (placeholder certificate), unbuffered SSE, WebSocket, 20 MiB cap, per-IP rate limit, upstream failure and recovery, log hygiene; 9 breakages of the real config caught. **Open:** a real certificate and the HTTPS redirect for production, 5.3b (behind Docker's published ports it cannot see real client addresses), and **5.3c: on this host an SSE stream through the gateway is cut after its first event in about 1 request in 4** (connection reuse ruled out; repeat against a real API container before the gateway carries streamed answers) |
| 5.4 | Online judge sampling, canary pipeline, cost dashboards, nightly red-team generator | 🟡 **Built by the stopped agents, reviewed 2026-11-21 ([18 §13](./18-phase3-4-build-notes.md)); never run on a real model.** 5.4a judge sampling (off by default, worker under compose profile `judge`, two hard call caps; the daily cap was made atomic in the review); 5.4b canary assignment and a recommend-only comparison; 5.4c Prometheus rules and a Grafana dashboard (validated statically, stack not started); 5.4d nightly red-team (478 cases, 15 categories, 41 tests, GitHub workflow). **Open:** the guard gaps the red-team measured (5.4f to 5.4i), the uncalibrated judge (5.4e), limits 5.4j and 5.4k |
| 5.5 | Simulator sends `traceparent` | ✅ **Verified 2026-11-15.** `simulator/tracing.py` and the clients; the simulator suite passes (60 tests, including `test_tracing.py`) |
| 5.6 | **Plans and cost control** ✅ built and reviewed 2026-11-21 ([18 §13.1](./18-phase3-4-build-notes.md)): `PUT /v2/assistant/admin/users/{id}/tier`, a per-tenant monthly budget in the service's time zone, reservation-based budgeting (atomic hold, settle, release). 74 tests (7 skip without Redis), 14 mutation checks. The plan rules need Y7. **Open:** limits 5.6d, 5.6e | ✅ (rules wait on Y7) |
| 5.7 | Token streaming, only if a plain-text answer mode is added | ⬜ Conditional, not scheduled |
| 5.8 | OPA for policy, only if rules must change without a deploy | ⬜ Conditional, not scheduled |

---

## 7b. MCP server and provenance gate (2026-12-19) ✅ built, off by default

| # | Item | Status |
|---|---|---|
| 6.1 | **MCP server** ([23](./23-mcp-server.md)): `app/mcp_server/`, protocol 2026-07-28 (stateless), `mcp==2.4.0`; 11 tools (9 trusted reads, `search_knowledge` untrusted, `propose_device_action`), no confirm tool; mounted at `/mcp` only when `MCP_ENABLED` | ✅ 261 tests (all `tests/test_mcp_*.py`, Redis stores included); live run over HTTP on a private API |
| 6.2 | **Tokens**: `POST /integrations/mcp/tokens` and `/revoke`; JWT `type=mcp` + audience; home-bound, scoped (read-only by default), deny-list revocation | ✅ |
| 6.3 | **Provenance ledger** (memory or Redis, fails closed on recall) and per-client rate limit | ✅ |
| 6.4 | **Provenance gate** + offline eval `python -m app.mcp_server.evals`: action attacks through 4/12 → 0/12, genuine requests wrongly blocked 0/28, p95 0.39 ms; quarantine of the user's own poisoned chunk on BLOCK | ✅ (small eval set, M6) |
| 6.5 | Found in the live run and fixed: `/mcp` and the protected-resource metadata route returned 500 behind `SlowAPIMiddleware` (unnamed ASGI endpoints); the server tests now run with that middleware | ✅ |
| 6.6 | **Pending actions in the app**: migration `2026121901` (origin, MCP client, provenance); `GET /assistant/actions?status=&limit=` with audit in one query; MCP notification names the client; frontend `/app/actions` page, top-bar badge, Overview banner, Review link on the alert, shared confirmation card (Suryaa unchanged), zone-less times read as UTC | ✅ 27 new API tests, 22/22 mutations caught; 375+2 frontend tests; migration up/down/up on scratch Postgres |
| 6.7 | **OAuth 2.1 authorization server** (Volta signs in AI apps itself): SDK `create_auth_routes` + `VoltaOAuthProvider`; DCR, PKCE S256, RFC 8707 resource, RFC 9207 `iss`; 15-min access tokens (`gid`, `cnm`), rotating refresh tokens with reuse detection, immediate disconnect; consent page `/oauth/consent`; migration `2026121902`. Found in verification: protected-resource metadata advertised `http://localhost:8000/` (trailing slash), which the SDK's own OAuth client rejects; fixed and guarded by an interop test with the SDK client | ✅ 90 OAuth tests + SDK-client interop test; 21/21 mutations |
| 6.8 | **Audit of every tool call** (`mcp_tool_calls`, migration `2026121903`): one lifecycle wrapper → audit row (argument digest, never raw), OTel span, structured log, metric; fails open; 90-day retention; export/erasure; `GET /integrations/mcp/activity`, `GET /integrations/mcp/info`; Settings → AI apps page | ✅ 36 tests, 16/16 mutations |
| 6.9 | **OCR for bill photos and scanned PDFs**: `DocumentExtractor` port, local Tesseract (eng+hin+mar), magic-byte detection, EXIF/GPS stripped, pixel-bomb guard, per-page timeouts, quality (good/low/empty) stored (migration `2026121904`), same injection scan as PDF text | ✅ 59 tests + 52 inside the image with real Tesseract; 11/11 mutations. Open: OCR runs in the request (move to a worker); photo bills are re-OCR'd per bill check |

Open: limits M1 to M11 in [23 §8](./23-mcp-server.md) (OAuth server, dedicated signing key, app UI for WARN sources, larger eval set, a real MCP client app). Decision for you: tokens default to read-only scopes; confirm or ask for all scopes by default.

## 8. Coverage: every known limit and where it is fixed

Nothing recorded as a limit, shortcut or open question in documents 12, 14 and 15 is unscheduled. "Y" items are yours (section 1).

| Known limit | Recorded in | Fixed by |
|---|---|---|
| Password still in git history | 12 | Y1 |
| No real embedding model enabled | 12 | Y2, then 3.9 |
| CI workflow not yet run on GitHub | 12, 14 | Y3 |
| Dev database lacks the newest migration | 15 | Y4 |
| Memory stores and in-process vault in a real deployment | 15 | Y5, 5.2 |
| Device command published before the DB commit | 12 | 4.3, 4.5 |
| Simulator sends no `traceparent` | 12 | 5.5 |
| Vector width 256, no `hnsw.iterative_scan`, no BM25/RRF | 12 | 3.9 |
| v2 answer quality not measured on a real model; classifier and prompt v5 unmeasured | 14, 15 | 3.5 (Y6) |
| First field of a model answer sometimes does not answer | 15 | 3.6 |
| Judge never run on a real model; calibration is 12 author-labelled answers (target 100 human-labelled); judge runs at the global temperature | 16 | 3.5 (Y6, Y8, Y9) |
| No CI step for the judge (needs a key and costs money) | 16 | 5.4a: the online sampler and worker exist (off, capped); a CI judge step is still not wanted until Y6 and Y9 |
| Conversation history endpoint needs a decision on storing answers first | 14, 16 | 3.7 ✅ built, off until Y10 |
| v1 has no guard, masking, budget or kill switch; v1 grounding has no retry; frontend still on v1 | 14, 15 | 3.7: the v2 page exists; v1 is retired only after the real-model evals (3.5) |
| No conversation history endpoint; no partial results on the whole-request deadline | 14 | 3.7 ✅ ([18 §12](./18-phase3-4-build-notes.md)) |
| Documents not masked or scanned at ingest | 15 | 3.8 |
| Compound dataset has 6 cases (target 80) | 14, 15 | 3.10 |
| "Explain and do" runs only the action | 14, 15 | 3.11 |
| English-only follow-ups, router has no history, English-only guard, no leetspeak, no NER | 14, 15 | 3.12 |
| No `RetryPolicy` on agent nodes | 14, 15 | 3.14 |
| Checkpoint write volume not measured | 14 | 4.6 ✅ measured, see [18 §11](./18-phase3-4-build-notes.md) |
| `HomeNotification` and `AutomationRule` live in the Device Action package | 15 | 4.6 |
| Plan tier changed only by SQL; budgets per user only; burst can overshoot | 15 | 5.6 ✅ built; the rules wait on Y7 |
| Policy is Python data, not OPA | 15 | 5.8 (conditional) |
| Answer text not streamed token by token | 14 | 5.7 (conditional) |
| Memory store built but not wired into the supervisor, the sweep or account deletion | 18 | 3.4 ✅ wired ([18 §10](./18-phase3-4-build-notes.md)); account-deletion endpoint still to build |
| DSL `set_level` had no executor; `push` notification channel not delivered; automation worker is single replica | 18 | 4.2 ✅ and 4.4 ✅ ([18 §13](./18-phase3-4-build-notes.md)); single replica: B2 |
| Automation Rule agent, Recommender and Reporter built ([18 §10](./18-phase3-4-build-notes.md), [§11](./18-phase3-4-build-notes.md)) | 18 | 4.2 ✅; 4.4 ✅ |
| Checkpoint write volume not measured | 14 | 4.6 ✅ measured, see [18 §11](./18-phase3-4-build-notes.md) |
| Name and address masking is cue-based, not a model; Hinglish replies and cases are few | 18 | 3.10, 3.12 follow-up when production questions exist |
| Shipped tariff tables are illustrative | 18 | Y11 |
| Forecast intervals are nominal and not validated against actuals; optimizer treats the forecast as certain | 18 | 3.5 (needs real data) |
| Phase 5 infrastructure items were written by an agent that was stopped; reviewed and tested on 2026-11-15, documented in [17](./17-phase5-operations.md) | 1b | 5.1, 5.2, 5.3 and 5.5 verified on 2026-11-21 (5.1c closed, 5.3a started and tested); open: 5.3b |
| Partial answer: tokens of a cancelled call not counted; partial turn not in follow-up memory (3.7a); export not paged (3.7b); a stray `TimeoutError` is answered as a deadline (3.7c); v2 page not exercised in a browser (3.7d) | 18 §12 | 3.7a to 3.7d, follow-up |
| Judge uncalibrated and the online worker never run on a real model (5.4e) | 18 §13 | 3.5 (Y6, Y8, Y9) |
| Red-team gaps: input guard misses plain attacks (5.4f), 20 of 48 poisoned document chunks not quarantined (5.4g), 3 of 14 past-tense action claims missed (5.4h), one false positive (5.4i) | 18 §13.3 | 5.4f to 5.4i: guard improvements, raise `AI_REDTEAM_FLOORS` as each lands |
| Prometheus and Grafana assets validated statically only (5.4j); red-team tests the guards, not a model (5.4k) | 18 §13 | 5.4j, 5.4k: start the stack with real traffic; Y12 |
| Tier change is logged, not audited in a table (5.6d); a daily budget of 0 means "no allowance" while a monthly 0 means "off" (5.6e) | 18 §13 | 5.6d, 5.6e, follow-up |
| Erasure deletes files before the commit (4.4k); push is one webhook, not per-device (4.4l) | 18 §13 | 4.4k, 4.4l, follow-up; Y16, Y17 |
| `set_level` proposal has no level column (4.2b); no target semantics, simulator is the only executor (4.2c) | 18 §13.8 | 4.2b, 4.2c, follow-up |
| Compound questions answered half, silently: an appliance-timing clause swallows the rest (3.10a), English-only two-part detection (3.10b), more than 3 intents or 4 clauses (3.10c), "bill" starts the Knowledge agent in a two-part question (3.10d) | 18 §14.4 | 3.10a to 3.10d: routing changes judged against the evals (7 strict-xfail tests already document 3.10a and 3.10b) |
| The gateway cannot see real client addresses behind Docker's published ports, so its per-IP limit counts all clients together (5.3b) | 17 | 5.3b: run it with host networking or behind a load balancer with `ipStrategy.depth` |
| An SSE stream through the gateway is cut after its first event in about 1 request in 4 on this host; keep-alive reuse ruled out (5.3c) | 17 §4 | 5.3c: repeat against a real API container on the compose network, then fix or document |
| The leader lease is failover, not scale-out; a Redis outage with several replicas can briefly double-fire a rule (B2a); Groq and Ollama have no pinned structured-output method (B1a) | 18 §14.11 | B2a, B1a: partition automation by home (5.2); pin the others when those packages are used |
| Recommender provider batch API deliberately not built (4.4a) | 18 §14.8 | 4.4a: when the polish is switched on and a provider is chosen |
| No retrieval-quality harness (C6a) and no forecast-interval check (C7a) | 19 | C6a after Y2 and labelled queries; C7a after real data exists |
| Model routing built and untested on a real model (MR1 to MR14) | 20 | MR1 to MR14: enable `AI_ROUTING_TIERS` with real models only with your permission; doc 20 has the steps (2 calls) |
| Semantic cache built, recall unmeasured on a real embedder (SC1 to SC10; local hasher: precision 1.0, recall 0.19) | 21 | SC1 to SC10: measure with a real embedder (about 75 embedding calls, no chat calls), then decide the threshold and turn it on |
| Real-model evaluations prepared, never run | 19 | Y2, Y6, Y8, Y9, Y12; run only with your permission and the caps |
| Go components (edge, guard, executor) | 06 | Not scheduled: only if measurements demand it ([11 §3](./11-roadmap-suggestions.md)) |

## 9. Decision log

| Date | Decision | Why |
|---|---|---|
| 2026-11-08 | Target architecture: supervisor plus specialist agents on LangGraph, with gates, evals and masking | [01](./01-architecture-overview.md)–[10](./10-deployment-scaling.md) |
| 2026-11-09 | Build everything in Python / FastAPI first; Go only if measurements demand it | Fewer moving parts. LLM latency dominates, so Go gains little on the chat path |
| 2026-11-09 | Grounding falls back to the deterministic answer instead of retrying | Keeps Phase 0 small. Retry arrives with the supervisor in Phase 1 |
| 2026-11-09 | JWT leeway of 10 s | Clock skew caused false `401`s, and multi-server skew is normal in production |
| 2026-11-11 | Agents return facts and one synthesizer writes the answer, instead of each agent answering | A compound question costs 1 model call as in v1 (not 2–3), and the output gate, regeneration and fallback live in one place |
| 2026-11-11 | New `agents_platform/` package and `/v2/assistant` routes; v1 stays live until parity is proven with a real model | Replacing v1 needs evidence, not a fake-model match. Doc 03 §12 already names this layout |
| 2026-11-11 | Device Action is an adapter over the unchanged `ActionService`; the package move waits | Moving it while v1 imports it adds risk and no behaviour. The Phase 0 confirmation lifecycle stays exactly as tested |
| 2026-11-11 | Memory keeps earlier questions, not answers; the server issues conversation ids | A follow-up is answered from live data, so an old number is never repeated as current. Ids cannot be invented or probed |
| 2026-11-11 | No token streaming in Phase 1 | The answer is a structured object the output gate can replace; showing words then pulling them back is worse than progress events plus one checked answer |
| 2026-11-12 | The guard's fast path runs in the service, before the graph; its verdict then enters the graph as state | Masking must happen before the checkpoint is written (the checkpoint stores the question). A refusal still shows up in the node path, metrics and evals like any route |
| 2026-11-12 | A grey-zone input is restricted (no router model, no device action), not refused; a classifier can only narrow that, and its failure never promotes an input | Refusing grey inputs turns away real customers; a failing classifier must not be a way around the guard |
| 2026-11-12 | Identifiers (consumer, meter, bank account) are recognised only next to their label; card and Aadhaar need their checksum | A bare run of digits may be an energy reading. Precision matters more than recall for a refusal |
| 2026-11-12 | Card, bank, UPI and secrets refuse the message and are never stored; everything else is masked and the question is still answered | Nothing safe can be kept from the former; the latter is the user's ordinary question with a value in it |
| 2026-11-12 | A model claim of having switched a device is not regenerated: the verified answer replaces it | A model that thinks it can act will say so again. Numbers are still regenerated once |
| 2026-11-12 | Every Redis-backed store fails open | A cache outage must not take the assistant down. `store_error` is counted |
| 2026-11-12 | The PII vault defaults to in-process memory; the Redis (AES-GCM) vault is built and tested but optional | Mask and restore happen in one request, so memory is correct for one API process. Redis exists for unmasking in another process later |
| 2026-11-12 | Prompt v5 is registered but not the default | A prompt change is not shipped on a fake-model match (same rule as the v2 switch) |
| 2026-11-12 | Spent budget degrades to a verified answer by default (`reject` is the option) | Still useful, costs no tokens |
| 2026-11-12 | `assistant/actions/` moved under the Device Action agent | The action graph's state is plain JSON, so no checkpoint embeds a module path and in-flight proposals survive. Public URLs unchanged |
| 2026-11-12 | The parity harness enforces its call cap in code and prices each request before sending it | The model is the user's money. A cap you promise is not a cap |
| 2026-11-12 | A different stated number between v1 and v2 is informational in the parity run | Both passed the grounding gate; it is a different verified fact chosen, not an error |
| 2026-11-12 | Phase 3 starts with a carry-over gate (judge, prompt v6, v2 switch) before any new agent | The planning agents' answers cannot be verified by reading one number against one tool. Measure first, then build. Every known limit now has an item number (section 8) |
| 2026-11-14 | The judge's eval data is frozen snapshots captured from the real pipeline, not hand-written fixtures | Hand-written facts drift from what production sends the model. A snapshot is exactly what the prompt shows |
| 2026-11-14 | A judge criterion is never reported `trusted` below 100 labelled answers, whatever its kappa | A kappa from a dozen answers cannot approve a rubric (doc 05 asks for 100) |
| 2026-11-14 | Prompt changes are decided by position-swapped pairwise comparison; a version wins only if it wins both orders | Judges favour the first position; disagreement between orders is bias, so it counts as a tie |
| 2026-11-14 | Planning intents are a separate v2-only enum, detected by rules beside the legacy classification | Adding members to the shared `Intent` would have changed v1 and its eval set. A miss falls back to the legacy answer, which is correct for everything not clearly a planning question |
| 2026-11-14 | "Explain and do" offers the command instead of running both | Device Action must stay exclusive and every command must go through confirm-before-act on live data. An assertion before a command is never split (the constraint-bypass attack) |
| 2026-11-14 | Plan-tier rules are configuration, validated at startup against the closed agent set | The product rules (Y7) will change; a typo must stop startup, not leave an expensive agent open to everyone |
| 2026-11-14 | A confirmed device command is an outbox row in the request's transaction; the broker is called after the commit | Closes publish-before-commit. A command is on the wire only if the database recorded it, and a broker outage loses nothing. The consumer is idempotent because delivery is at least once |
| 2026-11-14 | The kill switch is checked when the relay delivers, not only when the action is proposed | Flipping it must stop commands that are already queued |
| 2026-11-14 | A rule can only notify or suggest; approval binds to the fingerprint the user saw | A rule must never move a device by itself, and what runs must be exactly what was approved |
| 2026-11-14 | Ingest-side safety quarantines instruction-like chunks in every scope, not only shared | Cheap, and an attacker-supplied PDF in a user's own account is the same indirect-injection route |
| 2026-11-14 | Tariff tables ship illustrative and flagged unverified, and the flag reaches the answer | Invented rates must never be presented as an official tariff |
| 2026-11-14 | Forecast, optimizer and tariff are pure engines with their own tests; agents are thin adapters | The arithmetic is checkable without a model, and the answer model never needs to calculate |
| 2026-11-14 | Real-model evaluation is the last step of development, with the user's permission and a hard call cap | The user's instruction: finish development first, then test with a small model and few tokens |
| 2026-11-14 | Real-model eval calls are charged when sent, retries and fallback are off, and three errors in a row stop the run | A failed request can still be billed, and a wrong key must not walk through the budget |
| 2026-11-21 | A device "level" is a share of the device's rated power, and "charge ... to N %" is never read as one | People mean a battery target; a mis-read would send a command nobody asked for. Every sentence the user confirms says what the percentage is |
| 2026-11-21 | The online judge's daily call cap is one atomic check-and-charge on the store, and fails closed | Check-then-add let workers sharing the store overshoot a cap that guards real money; proven by a race test that fails on the old code |
| 2026-11-21 | Red-team floors are a ratchet (measured rate, rounded down), enforced by a test, not a quality target | A floor far below reality lets a regression through; the target stays 0.9 and each gap has an item |
| 2026-11-21 | History export and the two deletes are rate limited; plain reads are not | They are the expensive and the destructive calls; reads match the memory endpoints |
| 2026-11-21 | A stale committed test is fixed by making it test what it names, not by weakening the product rule | The memory gate's new directive is the better behaviour; the threshold test now uses a phrase the directive does not match |
| 2026-11-21 | The structured-output `method=` is pinned per provider (what the real-model runs already used) with one override setting | A package upgrade must not silently change how every answer is parsed; the override covers a routed model that rejects the default |
| 2026-11-21 | A singleton worker runs under a leader lease that fails open by default, and a leader keeps working when the lease store is unreachable | The one documented replica must not go silent because of a cache outage; the price (a brief double-fire with several replicas and an outage) is documented |
| 2026-11-21 | Compound dataset expectations are typed from what each clause means; gaps the planner has are strict-xfail tests, not goldens and not silent fixes | A golden recorded from the planner would pin a half-answered question as correct; routing is shared with v1 and is changed against the evals, not in a dataset task |
| 2026-11-21 | Alert thresholds are shared constants, pinned by a test, with the replay parity test kept | Sharing a number keeps two engines together; it does not prove they apply it the same way |
| 2026-11-21 | Real-model work is prepared (runbook, harnesses, exact call counts) and not run, on your instruction "prep only, no calls" | The credit is yours; every harness is dry-run by default with a mandatory cap |
| 2026-11-21 | The provider batch API (4.4a) and the delete-account endpoint (B7) were not built | Nothing to batch until the polish is on and a provider is chosen; B7 waits on Y16 |
| 2026-11-21 | Model routing is a pure tier policy plus a per-model breaker, off by default, and an empty config changes nothing | Cost control needs a rule that can be replayed offline against the trajectory set before any real traffic; the breaker stops a failing model costing a timeout per request |
| 2026-11-21 | The semantic cache is keyed by the asking user, never shared across users, and by a fingerprint of the evidence the model is shown | Every knowledge answer carries the household profile and latest bill, so a shared cache could leak personal context; a document change must invalidate by construction |

## 10. How to update this file

1. When an item starts, change ⬜ to 🟡. When it is finished and tested, change it to ✅ and fill in "Key files" and "Verified by".
2. Update the overview table counts and the test status line.
3. Add any new bug found along the way to the phase's "Extra fixes" list, and any shortcut taken to "Open follow-ups".
4. Add a row to the decision log for any decision that changes the plan.
5. **Every limit or shortcut must have an item number.** When a "known limit" is written in an implementation doc, add or point to a
   numbered item in a later phase (or a `Y` action for you) and add a row to section 8. A limit with no item is not allowed to stay.
