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
| Overview | `/app` | `WS /ws/energy`, `GET /energy/me/live`, `GET /energy/me/daily` (today and 7 days), `GET /v2/assistant/recommendations`, `POST /v2/assistant/recommendations/{id}/acted`, `GET /assistant/notifications`, `GET /onboarding/summary` | — |
| Live Flow | `/app/flow` | live, `GET /energy/me/hourly`, `GET /energy/me/profile` | — |
| Ask Suryaa | `/app/suryaa` | `POST /v2/assistant/me/ask/stream`, `GET /v2/assistant/conversations` (+ `/{id}/messages`), `GET /v2/assistant/memory`, `POST /assistant/actions/{id}/confirm` / `reject` | Feedback 👍/👎 is not sent anywhere (no endpoint) |
| Insights | `/app/insights` | `GET /energy/me/daily` (self-sufficiency) | 24 h forecast band, battery plan, best time to run, monthly comparison, 14-day import/export, banked credits |
| Bills | `/app/bills` | `POST/GET /knowledge/documents` (doc_type `electricity_bill`, `bill` fields), tariff from `GET /onboarding/summary` | Bill check (expected vs billed), ToD peak tile |
| What-if | `/app/bills/what-if` | — | Whole screen (calculated on the page in `lib/whatIf.ts`) |
| Recommendations | `/app/recommendations` | `GET /v2/assistant/recommendations`, `POST …/{id}/seen`, `/dismiss`, `/acted` | Acceptance stats, realised-savings history |
| Automation | `/app/automation` | `GET /v2/assistant/automations`, `POST …/{id}/pause` / `resume`, `DELETE …/{id}` | 4 automation modes, user-level kill switch |
| Rule builder | `/app/automation/new` | `GET /energy/me/profile` (devices), `POST /v2/assistant/automations` (dry run), `POST …/{id}/approve` (fingerprint), `DELETE` | Plain-language parsing is done on the page; no NL→rule endpoint is used |
| Alerts & health | `/app/alerts` | `GET /assistant/notifications`, `POST /assistant/notifications/scan`, `POST …/{id}/read`, live (energy balance, sensors, battery) | — |
| Outage | `/app/alerts/outage` | live (`grid.status`, battery), `GET /onboarding/summary` (reserve) | "Simulate outage" runs on the page only |
| Reports | `/app/reports` | `GET /v2/assistant/reports`, `GET …/{id}`, `GET …/{id}/html` (opened as a blob) | — |
| Documents | `/app/documents` | `GET/POST/DELETE /knowledge/documents`, `GET …/{id}/file` | — |
| Settings: Profile & home | `/app/settings` | `GET /auth/me`, `GET /onboarding/summary`, `GET /onboarding/homes` | Editing name and password |
| Settings: Tariff | `/app/settings/tariff` | `GET /onboarding/summary`, `PUT /onboarding/grid` | ToD slot editor |
| Settings: Notifications | `/app/settings/notifications` | `GET/PUT /auth/me/email-preferences` | Channel × type matrix, quiet hours |
| Settings: Access & privacy | `/app/settings/access` | `GET/DELETE /v2/assistant/memory`, `DELETE /v2/assistant/conversations`, data export (built in the browser from memory and conversations) | Members, roles, invites; account deletion |
| Admin | `/app/admin` | `GET /v2/assistant/admin/platform`, `PUT /v2/assistant/admin/flags/{flag}`, `GET /ready` (a 403 hides the page) | Platform tiles (homes, data rate, AI questions and cost), incidents |

## Backend endpoints needed to remove the sample data

| Feature | Suggested endpoint | Notes |
|---|---|---|
| Solar forecast and battery plan | `GET /energy/me/forecast?hours=24` → `{points:[{hour, low, likely, high}], battery:[{hour, soc}]}` | The logic already exists inside the `forecast` agent; it is only reachable through chat. |
| Best time to run | `GET /energy/me/best-times` | The optimiser exists in `agents_platform`. |
| Monthly comparison and import/export history | `GET /energy/me/range?from&to&bucket=day\|month` | Timescale keeps 90 days, but no range endpoint exists. |
| Banked net-metering credits | Field on the daily or range response | |
| Bill check | `GET /bills/{document_id}/check` | Expected vs billed, using meter data plus the tariff. |
| What-if simulator | `POST /energy/me/what-if` | `agents/bill_tariff/whatif.py` exists; it is only reachable through chat. |
| Recommendation history and outcomes | `GET /v2/assistant/recommendations?status=acted&include_expired=true` plus a measured `actual_savings_inr` | |
| Automation mode and user kill switch | `GET/PUT /v2/assistant/automation-settings` | Only admin feature flags exist today. |
| Outage simulation | `POST /energy/me/outage/simulate` (optional) | The page computes it today. |
| Profile editing, change password, delete account | `PATCH /auth/me`, `POST /auth/me/password`, `DELETE /auth/me` | `delete_account` exists as a service function only. |
| Household members and roles | `GET/POST/DELETE /households/{id}/members` | |
| Notification channel matrix and quiet hours | `GET/PUT /auth/me/notification-preferences` | Only the report-email toggle exists. |
| Answer feedback | `POST /v2/assistant/conversations/{id}/feedback` | |
| Admin platform stats and incidents | `GET /v2/assistant/admin/stats`, `GET /v2/assistant/admin/incidents` | |
| ToD tariff slots | Fields on `PUT /onboarding/grid` | The grid schema has no ToD windows or slabs. |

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

## To run it end to end

1. **Rebuild the Docker images.** `volta-backend:local` is two weeks old, so `volta-api-1` fails its health check and `ambient` crashes with `No module named app.workers.recommender`. Run `docker compose build`, then `./scripts/dev-up.sh`, which runs uvicorn from your working tree.
2. `cd frontend && npm run dev`, then open http://localhost:5173.
3. **Google sign-in.** It works unchanged with the current redirect URI, because cookies are scoped by host and not by port. Make sure `FRONTEND_URL` is `http://localhost:5173`.
4. **Optional flags:** `AI_HISTORY_STORE_ANSWERS=true` to show chat history in Suryaa, and `DEVICE_CONTROL_ENABLED=true` with `DEVICE_KILL_SWITCH=false` to let confirmation cards do more than reject.
