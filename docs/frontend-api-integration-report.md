# Frontend ↔ API integration report

Status of every React screen as of 28 Nov 2026: which backend APIs it calls, which parts still show sample data, and what the backend needs before the sample data can go.

- **Live**: real API data.
- **Sample**: fixture data from `frontend/src/mocks/index.ts`. These sections show a "Sample data" badge in the UI.

## How the frontend reaches the API

| Concern | Implementation |
|---|---|
| Base URL | `/api` (`VITE_API_BASE_URL`). The Vite dev and preview proxy rewrites `/api/*` to `http://localhost:8000/*` (`API_PROXY_TARGET`) and also proxies WebSockets. This mirrors the Traefik `/api` gateway. |
| Auth transport | `X-Auth-Transport: cookie` on `/auth/login`, `/auth/refresh` and `/auth/logout`. The refresh token lives only in the httpOnly, `SameSite=Strict` cookie `volta_rt`. The access JWT is kept in memory (Redux) and never written to storage. |
| Session | A silent `/auth/refresh` restores the session on boot. A 401 triggers one refresh and one retry; if that fails, the user is signed out. Refreshes are single-flight and serialised across tabs with Web Locks, because reusing a rotated refresh token revokes every session. Logout is shared across tabs with a BroadcastChannel. |
| Errors | `{success:false, error:{code,message}}` and FastAPI `{detail}` are both parsed into a typed `ApiError` (`src/api/errors.ts`). |
| Live data | `WS /ws/energy?token=…&household_id=…` writes each `live` frame into the TanStack Query cache. It reconnects with exponential backoff and jitter. Close code 4401 triggers a token refresh and a reconnect; 4403 and 1008 mark the socket offline. |
| Suryaa | `POST /v2/assistant/me/ask/stream` is read with a fetch reader (it is a POST, so it can't use EventSource). `status` frames drive the thinking text, and `final` carries the full `SupervisorResponse`. |

## Screen-by-screen

| Screen | Route | Live | Sample (needs backend) |
|---|---|---|---|
| Log in | `/login` | `POST /auth/login`, `GET /auth/me`, Google button → `GET /auth/google/login` | — |
| Register | `/register` | `POST /auth/signup`, then login | — |
| Contact / help & support | `/contact?topic=` | `POST /support/contact` (public; sends the access token when signed in so the request is linked to the account). Stored in `support_requests`; emails `SUPPORT_INBOX_EMAIL` and an acknowledgement to the sender | — |
| Verify email | `/verify-email?token=` | `POST /auth/email-verification/confirm`, `POST /auth/email-verification/request` | — |
| Forgot / reset password | `/forgot-password`, `/reset-password?token=` | `POST /auth/password-reset/request`, `POST /auth/password-reset/confirm` | — |
| Google callback | `/auth/callback` | Cookie set by the backend redirect, then `POST /auth/refresh`; `POST /auth/google/link-confirm` | — |
| Onboarding 1–6 | `/onboarding/:step` | `GET /onboarding/status`, `GET /onboarding/summary`, `PUT /onboarding/system` (after step 2), `PUT /onboarding/battery`, `PUT /onboarding/grid`, `PUT /onboarding/appliances`, `POST /onboarding/complete` | — |
| Home switcher (top bar) + Settings › Your homes | app shell, `/app/settings` | `GET /onboarding/homes`, `POST /onboarding/homes` (on the inverter step of `/onboarding/panels?new=1`), `POST /onboarding/homes/{id}/primary`; the active home is sent as `household_id` on every onboarding, energy and live (`/ws/energy`) call and remembered per user in localStorage | — |
| Overview | `/app` | `WS /ws/energy` (freshness from the reading timestamp; reconnect snapshot carries `stale`), `GET /energy/me/live` (polled only while the socket is down), `GET /energy/me/daily` (today; `has_data:false` before the first reading), `GET /energy/me/daily-range?from&to` (7 days in one request), `GET /energy/me/hourly`, `GET /v2/assistant/recommendations`, `POST /v2/assistant/recommendations/{id}/acted`, `GET /assistant/notifications`, `GET /onboarding/summary` | — |
| Live Flow | `/app/flow` | live (`grid.available`, `flows.grid_to_battery_kw`, `flows.solar_curtailed_kw`), `GET /energy/me/hourly` (refetched every 5 min), `GET /energy/me/daily` (today's kWh, same source as Overview), `GET /energy/me/profile` | — |
| Ask Suryaa | `/app/suryaa` | `POST /v2/assistant/me/ask/stream`, `GET /v2/assistant/conversations` (+ `/{id}/messages`), `GET /v2/assistant/memory`, `POST /assistant/actions/{id}/confirm` / `reject` | Feedback 👍/👎 is live (2026-12-04): `POST /v2/assistant/conversations/{id}/feedback`, with reason chips on 👎. |
| Insights | `/app/insights` | `GET /energy/me/forecast?hours=24` (forecast band with its day total = sum of the curve, battery plan for hybrid/off-grid with the reserve line, top-3 best times with ₹ per run; per-card status and notes), `GET /energy/me/profile` | — (self-sufficiency, 14-day import/export and monthly comparison removed: Overview and Reports cover them; banked credits removed until a correct net-metering settlement source exists) |
| Bills & documents (bill part; merged 2026-12-19, `/app/bills` → `/app/documents?type=bill`) | `/app/documents` | `POST/GET /knowledge/documents` (doc_type `electricity_bill`, `bill` fields), `GET /bills/{document_id}/check` (newest bill: expected from meter data on the shared tariff engine vs the amount payable; flagged only above max(₹100, 5%), with explanation lines), tariff tiles from `GET /onboarding/summary` (export tile by settlement mode, ToD tile only when the tariff has windows) | — (live 2026-12-04, agent E) |
| What-if | `/app/bills/what-if` | `POST /energy/me/what-if` (home's tariff, location yield, 30-day load and hourly shape, meter type; separate panel/battery payback, NPV, IRR, 25-year cash flow, PM Surya Ghar toggle, assumptions list), `GET /tariffs/presets` (optional price-on preset) | — (live 2026-12-04, agent E; `lib/whatIf.ts` keeps only display helpers and the signed-out landing teaser) |
| Recommendations | `/app/recommendations` | `GET /v2/assistant/recommendations` (open list: new/seen, not expired, not snoozed), `GET …/history?days=30` (acted + dismissed incl. expired, `acted_count`), `POST …/{id}/acted`, `/dismiss`, `/snooze?hours=4` | — ("Realised savings" removed: nothing measures it) |
| Automation | `/app/automation` | `GET /v2/assistant/automations`, `POST …/{id}/pause` / `resume`, `DELETE …/{id}`, `GET/PUT /v2/assistant/automation-settings` (per-home kill switch, checked by the executor, propose, confirm and the device outbox) | 4 automation modes — (kill switch live 2026-12-04, agent I) |
| Rule builder | `/app/automation/new` | `GET /energy/me/profile` (devices), `POST /v2/assistant/automations` (dry run), `POST …/{id}/approve` (fingerprint), `DELETE` | Plain-language parsing is done on the page (`features/automation/parseSentence.ts`); no NL→rule endpoint is used. Unapproved rules expire after 24 h. |
| Alerts & health | `/app/alerts` | `GET /assistant/notifications?category=alert\|update&before=` (paged, 50), `GET /assistant/notifications/summary`, `POST /assistant/notifications/read-all`, `POST /assistant/notifications/scan`, `POST …/{id}/read`, live (energy balance, data freshness), `GET /energy/me/profile`; alerts are raised every minute by `python -m app.workers.alerts` | — |
| Outage | `/app/alerts/outage` | live (`grid.available` / `grid.status`, battery SoC, load), `GET /energy/me/profile` (reserve `battery_minimum_soc_percent`, essential devices, inverter rating) | Backup estimate computed on the page (`features/alerts/outage.ts`) |
| Reports | `/app/reports` | `GET /v2/assistant/reports` (with `days_with_data`/`days_expected` for the Complete/Partial badge), `GET …/{id}` (bill estimate with the illustrative-tariff flag and banked units), `GET …/{id}/html` (shown in a fully sandboxed iframe in a tab opened on click) | — |
| Documents | `/app/documents` | `GET/POST/DELETE /knowledge/documents` (per active home via `household_id`; files tied to no home show under every home), `GET …/{id}/file` (RFC 5987 file name, `nosniff`, `no-store`) | — |
| Settings: Profile & home | `/app/settings` | `GET /auth/me`, `PATCH /auth/me` (name), `POST /auth/me/password` (current password required; signs out every other session, re-issues this device's token), `GET /onboarding/summary`, `GET /onboarding/homes` | — |
| Settings: Tariff | `/app/settings/tariff` | `GET /onboarding/summary`, `PUT /onboarding/grid` (slabs, fixed charge per kW or per month, duty % and base, FAC, ToD windows, settlement mode, year-end surplus rate, billing cycle, preset), `GET /tariffs/presets` (illustrative MSEDCL / BESCOM / TPDDL / generic) | — (live 2026-12-04, agent E) |
| Settings: Notifications | `/app/settings/notifications` | `GET/PUT /auth/me/notification-preferences` (in-app / email per category, quiet hours IST), `GET/PUT /auth/me/email-preferences` (report emails) | — |
| Settings: Privacy & data | `/app/settings/access` | `GET/DELETE /v2/assistant/memory`, `DELETE /v2/assistant/conversations` (both behind a confirm dialog), `GET /auth/me/export` (server-side complete JSON download), `DELETE /auth/me` (password, or typed email for Google-only accounts; erases everything, clears the session cookie) | Members, roles, invites (no members model; the page says so) |
| Admin | `/app/admin` | `GET /v2/assistant/admin/platform` (flags with `flag_sources`, models, budget, guard, routing, prompts), `GET /v2/assistant/admin/stats` (users, homes, AI questions today), `PUT`/`DELETE /v2/assistant/admin/flags/{flag}` (confirm dialog; reset to baseline), `GET /ready` (only a 401/403 hides the page; other errors render degraded) | Telemetry data rate, AI cost, incidents |

## Backend endpoints needed to remove the sample data

| Feature | Suggested endpoint | Notes |
|---|---|---|
| Solar forecast and battery plan | `GET /energy/me/forecast?hours=24` | Live (2026-12-04, agent F). |
| Best time to run | part of `GET /energy/me/forecast` (`best_times`) | Live (2026-12-04, agent F). |
| Monthly comparison and import/export history | `GET /energy/me/range?from&to&bucket=day\|month` | Timescale keeps 90 days, but no range endpoint exists. |
| Banked net-metering credits | Field on the daily or range response | Settlement source now exists (agent E): `ExportRules.surplus_settlement_per_kwh` (APPC) and `MonthlyUsage.settle_surplus` in the shared engine; daily savings value banked units at that rate. No endpoint exposes a running balance yet. |
| Bill check | `GET /bills/{document_id}/check` | Live (2026-12-04, agent E). |
| What-if simulator | `POST /energy/me/what-if` | Live (2026-12-04, agent E; `bill_tariff/investment.py`). |
| Recommendation history and outcomes | `GET /v2/assistant/recommendations/history` | History live (2026-12-04). Measured outcomes (`actual_savings_inr`) still missing, so the UI shows none. |
| Automation mode and user kill switch | `GET/PUT /v2/assistant/automation-settings` | Kill switch live (2026-12-04, agent I; per home). Automation modes still missing. |
| Outage simulation | `POST /energy/me/outage/simulate` (optional) | The page computes it today. |
| Household members and roles | `GET/POST/DELETE /households/{id}/members` | |
| Notification channel matrix and quiet hours | `GET/PUT /auth/me/notification-preferences` | Live (2026-12-04). No push channel exists, so none is offered. |
| Answer feedback | `POST /v2/assistant/conversations/{id}/feedback` | Live (2026-12-04). |
| Admin incidents and telemetry rate | `GET /v2/assistant/admin/incidents` | `GET /v2/assistant/admin/stats` exists (SQL counts); readings live in TimescaleDB and are not counted. |
| ToD tariff slots | Fields on `PUT /onboarding/grid` | Live (2026-12-04, agent E): `tod_windows`, `slabs` and the rest of the tariff detail. |

## Backend changes made for this work

- **Cookie session transport** in `backend/app/modules/auth/cookies.py`, `router.py` and `oauth_router.py`:
  - opt-in through the `X-Auth-Transport` header
  - Origin allow-list check (CSRF defence)
  - `remember` flag that chooses a session cookie or a 7-day cookie
  - refresh rotation from the cookie, with the cookie cleared on a failed refresh
  - Google callback redirects browsers to `FRONTEND_URL/auth/callback` with the cookie set; the JSON response is kept for API clients
  - Tests: `backend/tests/test_auth_cookie.py`, 10 tests. Together with the existing auth and OAuth tests, 25 pass. Two mutations (dropping the Origin check, dropping httpOnly) are caught by the tests.
- **Config**:
  - new settings `AUTH_COOKIE_NAME`, `AUTH_COOKIE_PATH`, `AUTH_COOKIE_SECURE`, `AUTH_COOKIE_SAMESITE`
  - `.env`: `FRONTEND_URL=http://localhost:5173` and `AUTH_COOKIE_PATH=/api/auth`
  - `.env.example` documents all of these
- **Device actions waiting for confirmation, and who asked for them** (2026-12-19). Proposals can now come from an MCP client (`propose_device_action`) as well as the app, so the app needs a "waiting for you" list that says where each one came from.
  - `GET /assistant/actions` takes `status` (`rejected | awaiting_confirmation | expired | cancelled | queued | applied | failed`, optional) and `limit` (1–50, default 20; out of range or an unknown status is the usual 400 `validation_error`). `household_id` works as before. Newest first; only the caller's own proposals for that home.
    - `status=awaiting_confirmation` returns only proposals that can be confirmed right now: past-deadline rows are left out (they read as `expired`), and a confirmation in progress still counts as waiting.
    - `status=expired` returns proposals the sweep marked expired and those past their deadline that it has not reached yet.
  - Each list item now includes its `audit` events (before, the list returned `audit: []`). They are loaded in one query.
  - `ActionResponse` (list, `GET /assistant/actions/{id}`, propose, confirm/reject) has new fields:
    - `origin`: `"app"` or `"mcp"`
    - `origin_client`: the MCP client name, e.g. `"claude-desktop"`; null for the app
    - `request_text`: the request as written, for "Asked: …"
    - `provenance`: MCP proposals only, `{verdict: "allow" | "warn", reasons: string[], sources: [{kind, ref, title, page, trust: "trusted" | "untrusted"}]}`. A `block` verdict never creates a proposal, so it never appears here.
    - `created_at`
  - The `action_waiting_confirmation` notification's `ref_id` is still the proposal id. For an MCP proposal its body names the client: "Confirm turning on the water heater (requested by claude-desktop via MCP)."
  - Storage: migration `2026121901` adds `action_proposals.origin` (default `'app'`), `origin_client` and `provenance_json`, plus the index `ix_action_proposals_pending (user_id, household_id, status)`.
  - Tests: `backend/tests/test_action_pending_api.py`, plus origin assertions in `test_mcp_tools.py` and `test_mcp_server.py`.

## To run it end to end

1. **Rebuild the Docker images.** `volta-backend:local` is two weeks old, so `volta-api-1` fails its health check and `ambient` crashes with `No module named app.workers.recommender`. Run `docker compose build`, then `./scripts/dev-up.sh`, which runs uvicorn from your working tree.
2. `cd frontend && npm run dev`, then open http://localhost:5173.
3. **Google sign-in.** It works unchanged with the current redirect URI, because cookies are scoped by host and not by port. Make sure `FRONTEND_URL` is `http://localhost:5173`.
4. **Optional flags:** `AI_HISTORY_STORE_ANSWERS=true` to show chat history in Suryaa, and `DEVICE_CONTROL_ENABLED=true` with `DEVICE_KILL_SWITCH=false` to let confirmation cards do more than reject.
