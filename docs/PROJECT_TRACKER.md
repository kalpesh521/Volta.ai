# Volta.ai project tracker

The one place to see what is done, what is in progress, what is broken and what comes next.
Detailed history of the AI assistant phases stays in [multi-agent/13-progress-tracker.md](./multi-agent/13-progress-tracker.md).

**How to use this file**

- Update it at the end of every work session: move items between sections, add the date, keep IDs stable.
- IDs: `T-nn` task, `B-nn` bug, `Y-nn` decision or action only the owner can take (same numbers as the AI tracker).
- Status: ✅ done · 🟡 in progress · ⏳ waiting on a decision or input · 🔴 open bug · ⬜ not started.
- A task is ✅ only when its tests pass and it was checked in the running app where it has a screen.

---

## 1. Snapshot

| | |
|---|---|
| Last updated | 2026-12-26 |
| Branch | `main`, level with `origin/main` at `8d8b023` (2026-12-19) |
| Working tree | 2026-12-26 round in progress (section 3), not committed |
| Backend tests (2026-12-19) | 4,389 pass, 3 fail (pre-existing, `test_conversation_history.py`, environment-driven), 60 skip, 7 xfail. Run with `MCP_ENABLED=false` |
| Frontend tests (2026-12-19) | 511 pass; lint clean; typecheck/build blocked only by the in-progress `src/api/uploadProgress.test.ts` |
| Local stack | `docker compose up -d --build --wait`, web app `cd frontend && npm run dev` (http://localhost:5173) |

---

## 2. Product areas

| Area | Status | Notes | Docs |
|---|---|---|---|
| Telemetry pipeline (RabbitMQ → ingest → Timescale + Redis → WebSocket) | ✅ | Duplicate-safe, DLQ, multi-replica | [telemetry_ingest.md](./telemetry_ingest.md) |
| Simulator (demo homes) | ✅ | Weather, PV, battery, grid, devices; stops for homes with a real inverter | [simulator.md](./simulator.md) |
| Real inverter connectors | 🟡 | SolarEdge, Fronius, webhook live; Growatt and Huawei being built (T-03) | [inverter-connectors.md](./inverter-connectors.md) |
| Auth (email + Google, cookie refresh, verification, reset, delete account) | ✅ | `DELETE /auth/me` exists | [auth.md](./auth.md) |
| Onboarding (system, inverter, battery, appliances, tariff) | ✅ | | [onboarding.md](./onboarding.md) |
| Web app (landing, marketing pages, dashboard, live flow, settings) | ✅ | React 19 + Vite, light and dark theme | [JS-README.md](./JS-README.md) |
| Suryaa assistant (v1 `/assistant`, v2 supervisor `/v2/assistant`) | 🟡 | Built and tested with fake models; real-model evaluations not run (Y-06, Y-09, Y-12) | [ai_architecture.md](./ai_architecture.md), [multi-agent/](./multi-agent/README.md) |
| Alerts (power cut, low battery, voltage, inverter offline, underperformance) | 🟡 | False "inverter offline" after stack downtime being fixed (T-01) | |
| Automation rules (propose → approve → notify) | ✅ | Connector-aware staleness since 2026-12-19 | |
| Device actions (confirm before act, outbox, device acks) | ✅ | Real devices not integrated; virtual mode for connector homes | |
| Reports (daily summary, weekly/monthly, email) | 🟡 | 0 kWh daily summary on a day with data being fixed (T-01) | |
| Bills and tariffs (bill check, what-if, tariff engine) | ⏳ | Tariff tables are illustrative (Y-11) | |
| Knowledge and documents (upload, OCR, retrieval) | ✅ | Real embedding model not chosen (Y-02); upload progress in progress | |
| Email (Resend/SendGrid, queue worker) | ✅ | Provider key set locally; sending domain verification is yours (Y-20) | [multi-agent/22-email.md](./multi-agent/22-email.md) |
| MCP server for outside AI agents | ✅ | Off by default (`MCP_ENABLED`) | [multi-agent/23-mcp-server.md](./multi-agent/23-mcp-server.md) |
| CI | ⏳ | Workflows exist (`backend-ci.yml`, `redteam-nightly.yml`); first GitHub run is yours (Y-03) | |

---

## 3. Current round (started 2026-12-26)

| ID | Task | Status | Notes |
|---|---|---|---|
| T-01 | Alert and summary correctness: no "inverter offline" for demo homes, startup grace for the alert worker, never report 0 kWh for missing data | ✅ (code + 17 tests; live after `docker compose up -d --build --wait`) | Cause found: the stack was off overnight; the alert fired 40 s before the simulator resumed. 24 Dec summaries said 0.0 kWh on a day with data |
| T-02 | Browser check of connection settings and the data-source badge against the real backend | ✅ | Webhook connect → reading → "Live from Webhook" → estimated home load → battery "—" → simulator stops → disconnect all worked. Found B-01 to B-05 |
| T-03 | Growatt and Huawei FusionSolar adapters | ✅ Growatt live (fixture-tested, never a real account); Huawei built but hidden as "coming soon" until its grid/battery sign conventions are checked on a real plant | From the vendors' public API docs; unconfirmed fields stay empty, not guessed |
| T-04 | Connector metrics, webhook rate limit per home, each home's real timezone | ✅ (131 connector tests; migration `2026122601`) | Timezone from geocoding the home's location at save time |
| T-05 | "Estimated" marker on screen for values calculated, not measured | 🟡 | Built: "est." tag on Overview, Live Flow and Suryaa live context, never for demo data; 520 frontend tests pass. Browser look still to check in T-07 |
| T-06 | Real SolarEdge trial | ⏳ | Needs a real site's API key and site ID from you |
| T-15 | Hide plan tiers in code and UI behind `PLAN_TIERS_ENABLED` (off) | ✅ | Backend `PLAN_TIERS_ENABLED` + frontend `VITE_PLAN_TIERS_ENABLED`, both off: everyone gets every feature on the free token budget, no tier in responses, admin tier API 404, /pricing and nav link gone (checked in browser) |
| T-16 | Landing 3D story: two new stops, "Works with your inverter" and "Use Volta from your AI apps" (MCP) | ✅ | 14 stops: inverter = stop 03, AI apps = stop 08; feature tiles, FAQ, footer Pricing link removed; Huawei shown as "soon". Known: floating 3D labels hidden under reduced motion (old behaviour) |
| T-18 | Landing polish: AI-apps stop redesigned (chat that plays out, HUD orb, holo chat tiles), floating labels never overlap copy, card or each other (`labelLayout.ts`), scene nudged right below 1280 px, pages open at the top | ✅ | Checked all 14 stops at 1920, 1440, 1366, 1280, 1024 and 390 px |
| T-19 | MCP stop drawn as an MCP diagram (Volta data → MCP hub → any MCP AI app, device lock), labels checked against the real MCP tools; research report on hill-climbing optimisation in `docs/research/hill-climbing-optimization.md` | ✅ | Next candidate from the report: retrieval-tuning eval loop (no chat-model calls) |
| T-20 | Humanised copy: em/en dashes removed from visible app and landing text, AI answers cleaned by `plain_dashes` (backend) / `plainDashes` (frontend); inverter picker redesigned as cards (`ProviderPicker`); MCP agent label "Your AI assistant" | ✅ | Kept on purpose: "—" as the empty-value placeholder in number tiles; old prototype HTML files in `frontend/public/` not touched |
| T-17 | Trial without real hardware: a mock inverter that replays realistic vendor responses through the real adapter, worker and UI | ⬜ | Answer to T-06 while no SolarEdge site is available |
| T-07 | Fix B-01 to B-05, full test suites, repeat the browser check, update docs | ✅ | 2026-12-26: backend 4524 passed (the 4 failures re-run green after the B-08 fix: 3 history tests, 1 one-off timing failure), frontend 553/553, stack rebuilt; browser: est. tags, inverter picker (Growatt live), stops 03/08 clean |

---

## 4. Open bugs

| ID | Bug | Where | Found |
|---|---|---|---|
| B-01 | ✅ fixed 2026-12-26 (uses `API_PUBLIC_URL`): Webhook address shown to the user is built from the request (`http://localhost:5173/energy/...`, missing `/api`), so devices cannot reach it. Should use `API_PUBLIC_URL` | `backend/app/connectors/router.py` | 2026-12-26 |
| B-02 | ✅ fixed 2026-12-26 (unit-tested; browser re-check in T-07): Live Flow header warns "data may no longer be current" after 30 s for inverter homes, which update every 5–15 min | frontend live header | 2026-12-26 |
| B-03 | ✅ fixed 2026-12-26 (unit-tested; browser re-check in T-07): "Native connector not available" note shown twice on the connection page | `ConnectionSettings.tsx` | 2026-12-26 |
| B-04 | ✅ fixed 2026-12-26 (unit-tested; browser re-check in T-07): Webhook "Test connection" says "here is what your inverter reports" and lists nothing | `ConnectionSettings.tsx` | 2026-12-26 |
| B-05 | ✅ fixed 2026-12-26 (unit-tested; browser re-check in T-07): Capability list says "Home use — not reported" when it is shown as an estimate | `features/connection/view.ts` | 2026-12-26 |
| B-06 | ✅ fixed 2026-12-26: False "inverter offline" alert after our own stack was down (tracked as T-01) | alerts | 2026-12-26 |
| B-07 | ✅ fixed 2026-12-26 (cause: simulator's in-memory "today" counters reset on restart): Daily summary "0.0 kWh" on a day with data (tracked as T-01) | reports | 2026-12-26 |
| B-08 | ✅ Fixed 2026-12-26: history tests pin the switch; turn timestamps never go back (WSL clock steps broke page order) | `history/service.py`, `test_conversation_history.py` | 2026-12-19 |
| B-10 | 🔴 Backend tests queue real emails on the live broker (591 welcome emails reached Resend in one run) | backend tests / Celery broker | 2026-12-26 |
| B-09 | ✅ Fixed 2026-12-26: console mail provider redacts link tokens and masks recipients; `EMAIL_CONSOLE_SHOW_LINKS` dev-only | `mail/providers.py` | 2026-11-21 |

---

## 5. Backlog (in priority order)

| ID | Task | Why |
|---|---|---|
| T-08 | Commit the 2026-12-26 round once T-07 passes | Keep `main` releasable |
| T-09 | Fix B-08 and B-09 ✅ (2026-12-26) | Green suite; no secrets in logs |
| T-10 | Fronius DNS-rebinding protection (connect to the checked IP) | Known connector limit |
| T-11 | Real device control for connector homes (smart plugs, EV chargers: Home Assistant, Tuya or OCPP) | Device actions are virtual for real homes |
| T-12 | Real-model evaluations from [19-real-model-runbook.md](./multi-agent/19-real-model-runbook.md) (~78 calls for the smallest slice) | Only with your approval and caps (Y-06, Y-12) |
| T-13 | Compound-question gaps 3.10a–d and red-team guard gaps 5.4f–i | From the AI tracker |
| T-14 | Retrieval-quality and forecast-interval harnesses | Need labelled queries (Y-02) and real data |

---

## 6. Waiting on you

| ID | Decision or action | Blocks |
|---|---|---|
| Y-01 | Password in git history: checked 2026-12-26. The leaked `volta_user` password (old `backend/.env.example`, commits up to `d5a1841`) **no longer works** on the local Postgres 14 at :5432. Left for you: (1) if you reused that password anywhere else, change it there; (2) the old README has a Neon URL with an example-style host (`ep-cool-name-12345`): if you ever had a Neon project, reset its password in the Neon console; (3) your local Postgres 14 listens on all interfaces (`listen_addresses = '*'`): set it to `localhost` unless you need it; (4) optional history purge with `git filter-repo` + force push (rewrites every commit; teammates must re-clone) | Any shared or production use |
| Y-02 | Choose a real embedding model, add its key, run `python -m app.modules.knowledge.reembed` | Retrieval quality |
| Y-03 | Run the CI workflow once on GitHub | Trusting CI |
| Y-06, Y-12 | Approve a real-model evaluation budget | T-12 |
| Y-07 | Plan tier rules: who is Plus, what Free may not do. Until you decide, tiers are hidden behind `PLAN_TIERS_ENABLED` (backend) and `VITE_PLAN_TIERS_ENABLED` (frontend build), both off: every user gets every feature and one token budget (the `_FREE` limits), no pricing page, link, plan name or upgrade prompt anywhere. Set both to `true` to bring today's tier rules back | Paid features |
| Y-08, Y-09 | Judge calibration labels and a judge model | Judge scores |
| Y-11 | Official tariff orders for your DISCOMs | Showing rupee figures as official |
| Y-15 | Confirm or revert supervisor checkpoint durability `exit` | Production config |
| Y-17 | Screens or push for recommendations and reports; PDF export? | Product scope |
| Y-19 | May an unverified email address use the product? | Verification enforcement |
| Y-20 | Verify the sending domain (SPF, DKIM) with the email provider | Email deliverability |
| Y-22 | Set `CONNECTOR_SECRET_KEY` in production | API and connector worker refuse to boot without it |
| Y-23 | A real SolarEdge site (API key + site ID) for T-06 | Real-system trial |

Resolved since the AI tracker was last updated (verified 2026-12-26): Y-16 (delete account endpoint exists), Y-18 (API rebuilt, 36 `/v2/assistant` routes live), Y-21 (`/reset-password` and `/verify-email` pages exist), Y-04/Y-13 (migrations run by compose's `migrate` service).

---

## 7. Done log

| Date | What | Commit |
|---|---|---|
| 2026-12-19 | Inverter connectors (SolarEdge, Fronius, webhook), normalizer, nullable battery fields, connection settings page, MCP server and pending actions | `8d8b023` |
| 2026-12-12 | Report scheduler, refresh grace, device acks, tariff engine, chat history switch, light theme fixes | `8d724f8` |
| 2026-12-08 | Tab audit fixes: security, home scoping, alerts worker, Suryaa formats, simulator realism | `2e101f5` |
| 2026-11-29 | Landing, auth and dashboard screen optimization | `ab04311`, `93d14e0`, `f0e4b55` |
| 2026-11-28 | React web app: 3D landing, dashboard, Suryaa widget, cookie auth | `974b307` |
| 2026-11-21 | Email system (Resend, SendGrid, verification, alerts, reports); model routing, semantic cache, leader lease | `89cb8ff`, `adaab11` |
| 2026-11-15 | Memory wiring, rule agent, recommender, reporter, checkpoint metering | `95733e7` |
| 2026-11-14 | Phase 3–4 planning agents, outbox, automation rules, memory store, judge | `5618d54` |
| 2026-11-12 | Phase 2 guardrails, budgets, kill switches, registry | `21aea53`, `92e21c9` |
| 2026-11-11 | Phase 1 supervisor with energy, knowledge and device-action agents | `4d3dcd9` |
| 2026-11-09 | Phase 0 hardening: durable checkpoints, rate limits, tracing, metrics, grounding guard | `8b72e13` |
| 2026-11-08 | OpenRouter provider, full Docker Compose stack; confirm-before-act device control, alerts, recommendations | `3b615e6`, `61a451a` |
| 2026-10-04 | AI assistant with LangChain/LangGraph, knowledge management | `cff98e2`, `440123f` |
| 2026-09-13 | Energy dashboard, tariff defaults, device priority, assistant context endpoints | `6dd8c75`, `52d03cb` |
| 2026-08-30 | RabbitMQ ingestion and Redis caching | `6aae0a2` |
| 2026-08-29 | End-to-end telemetry with Redis, TimescaleDB, WebSocket | `deb1f61` |
| 2026-08-23 | Simulator data generation | `9f5ea03` |
| 2026-08-22 | Onboarding API design | `d53beb9` |
