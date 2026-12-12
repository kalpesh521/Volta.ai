# Volta backend

FastAPI service for Volta.ai: auth (password + Google OAuth2/OIDC), onboarding,
energy reads and live WebSocket, the Suryaa assistant, alerts, reports, billing,
and the background workers. Async SQLAlchemy 2.0 on PostgreSQL, TimescaleDB for
telemetry, Redis, RabbitMQ.

System overview: [docs/ARCHITECTURE.md](../docs/ARCHITECTURE.md). Auth details: [docs/auth.md](../docs/auth.md).

## Stack

- **Python 3.12**, **FastAPI**
- **PostgreSQL** + **SQLAlchemy 2.0 (async)** + **Alembic** migrations
- **Pydantic v2** / **pydantic-settings**
- **PyJWT** (HS256) for short-lived access tokens, **passlib[bcrypt]** for password hashing
- Refresh tokens are **not JWTs**: they are opaque random strings (`secrets.token_urlsafe(64)`); only their SHA-256 hash is stored, and each one is rotated on use
- **httpx** + **PyJWT's JWKS client** for Google OAuth2 / OIDC verification
- **slowapi** for rate limiting
- **pytest** + **httpx.AsyncClient** for integration tests (SQLite in-memory)
- **LangChain** + **LangGraph** for the Suryaa assistant (any LLM provider). It reads energy data and can
  propose device actions, but a device command is sent only after the user confirms it

## Project layout

```
backend/
  main.py                 ASGI re-export (`uvicorn main:app`)
  app/
    main.py               FastAPI app: CORS, rate limit, routers
    core/                 shared infra (config, db, security, get_current_user)
    ai/                   AI platform: settings, provider registry, model factory, LLM gateway
    models/               shared ORM tables + Alembic barrel (User, tokens, …)
    modules/
      auth/               vertical slice: router, service, repos, oauth, schemas
      onboarding/         vertical slice: router, service, repo, models, schemas
      energy/             live / daily / hourly telemetry reads
      assistant/          AI assistant (v1): domain, prompts, tools, LangGraph graph, actions, API
    agents_platform/      multi-agent assistant (v2): supervisor, specialist agents (agents/device_action is the confirm-before-act workflow), guardrails, budgets, registry, conversations, evals, API
  tests/                  pytest suite (outside the app package)
  alembic/                migrations
```

Request flow (inside each module): `router` → `service` (business logic, e.g.
"don't leak whether an email exists") → `repository` (DB reads/writes) →
`model`. Shared authn is `get_current_user` in `app/core/deps.py`. Auth-specific
wiring is `app/modules/auth/deps.py`.

## 1. Database: Neon (cloud, current) or local PostgreSQL (later)

The app reads its DB connection from a single `DATABASE_URL` + `DB_SSL_REQUIRED`
pair in `.env` - nothing else in the code changes when you switch between a
hosted DB (Neon) and a local Postgres instance.

### Option A: Neon (what you're using now)

1. Go to [neon.tech](https://neon.tech), sign up, create a project (e.g. `volta-auth`).
2. On the project dashboard, copy the connection string. Neon gives you
   something like:
   ```
   postgresql://neondb_owner:AbCdEf123@ep-cool-name-12345.us-east-2.aws.neon.tech/neondb?sslmode=require
   ```
3. Translate it into `.env` as **two separate fields** (see step 2 below for
   the full `.env` setup):
   - `DATABASE_URL` = the same string, but:
     - scheme changed from `postgresql://` to `postgresql+asyncpg://`
     - the `?sslmode=require` suffix **removed** (asyncpg doesn't parse it the
       way psycopg2 does - see the comment in `.env.example`)
   - `DB_SSL_REQUIRED=true`

   Example:
   ```env
   DATABASE_URL=postgresql+asyncpg://neondb_owner:AbCdEf123@ep-cool-name-12345.us-east-2.aws.neon.tech/neondb
   DB_SSL_REQUIRED=true
   ```
4. Skip straight to step 4 ("Run the database migration") below - no local
   Postgres install, no pgAdmin, no service to start. You can browse/query
   your tables in Neon's own browser SQL editor.

### Option B: Local PostgreSQL (when you're ready to switch)

Only two things change - the rest of the app is untouched:

```env
DATABASE_URL=postgresql+asyncpg://volta_user:volta_password@localhost:5432/volta_auth
DB_SSL_REQUIRED=false
```

Then run `alembic upgrade head` again to create the schema on the new
(empty) database - migrations recreate structure, not data. If you also need
the actual rows, `pg_dump`/`pg_restore` from Neon to local separately; that's
a data-migration step, not a code change.

The rest of this section walks through installing local Postgres, in case
you set it up later:

You already have PostgreSQL 14 installed but it isn't running. From your own
terminal (not this sandbox - it needs real `sudo`):

```bash
# Start the PostgreSQL service
sudo service postgresql start
# or, if using systemd:
sudo systemctl start postgresql

# Confirm it's up
pg_isready
```

Create the app's database and a dedicated user (avoid using the `postgres`
superuser for the app):

```bash
sudo -u postgres psql -c "CREATE USER volta_user WITH PASSWORD 'volta_password';"
sudo -u postgres psql -c "CREATE DATABASE volta_auth OWNER volta_user;"
sudo -u postgres psql -c "GRANT ALL PRIVILEGES ON DATABASE volta_auth TO volta_user;"
```

Verify you can connect:

```bash
psql "postgresql://volta_user:volta_password@localhost:5432/volta_auth" -c "\conninfo"
```

(Optional) create a second database for running tests against real Postgres
instead of the default in-memory SQLite test setup:

```bash
sudo -u postgres psql -c "CREATE DATABASE volta_auth_test OWNER volta_user;"
```

## 2. Configure environment variables

```bash
cp .env.example .env
```

Edit `.env`:
- `DATABASE_URL` - matches what you created above by default.
- `JWT_SECRET_KEY` - generate a real one:
  ```bash
  python -c "import secrets; print(secrets.token_urlsafe(64))"
  ```
- `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` / `GOOGLE_REDIRECT_URI` - from
  [Google Cloud Console](https://console.cloud.google.com/apis/credentials)
  (create an OAuth 2.0 Client ID, add `http://localhost:8000/auth/google/callback`
  as an authorized redirect URI). You can leave these as placeholders if you're
  not testing the Google login flow locally.
- `CORS_ORIGINS` - list of your frontend origin(s).

## 3. Install dependencies (you already have a `venv` on Python 3.12)

```bash
source venv/bin/activate
pip install -r requirements.txt
```

## 4. Run the database migration

```bash
alembic upgrade head
```

This creates `users`, `refresh_tokens`, `auth_providers`, and
`password_reset_tokens`.

To generate a new migration after changing a model:

```bash
alembic revision --autogenerate -m "describe your change"
alembic upgrade head
```

## 5. Run the API

```bash
uvicorn main:app --reload
```

Visit `http://localhost:8000/docs` for interactive Swagger UI, or
`http://localhost:8000/health` for a liveness check.

### Ingest worker (RabbitMQ → Timescale → Redis)

Separate process from uvicorn. Validates ticks, upserts TimescaleDB
(`telemetry_ticks` hypertable), updates Redis live state, then ACKs.
Poison JSON goes to `telemetry.ingest.dead`. Start compose, then:

```bash
cd backend
source venv/bin/activate
python -m app.workers.ingest
```

Dashboard live WebSocket (user JWT):

```text
ws://127.0.0.1:8000/ws/energy?token=<access_token>&household_id=home_001
```

Open the HTML dashboard against the backend:

```text
http://127.0.0.1:8765/suryaa-dashboard.html?source=backend&token=<access_token>&household=home_001
```

(or serve `frontend/public/suryaa-dashboard.html` and pass the same query).

If the queue was created by the simulator before the worker existed, delete
it once so it can be redeclared with a dead-letter exchange:

```bash
docker compose exec rabbitmq rabbitmqctl delete_queue telemetry.ingest -p volta
```

## 6. Run the tests

```bash
pytest -v
```

The suite runs against an in-memory SQLite database (via `aiosqlite`) so it
needs no live Postgres and each test is isolated in its own rolled-back
transaction. All models use a portable `GUID` column type
(`app/core/types.py`) specifically so the same models work identically on
Postgres in production and SQLite in tests. Google OAuth tests use a fake
`OAuthProviderClient` injected via `dependency_overrides` - no network calls.

## API summary

| Method | Path                          | Auth        | Notes |
|--------|-------------------------------|-------------|-------|
| POST   | `/auth/signup`                | -           | 201 + user (`name`, email; no password) or 409 if email taken |
| POST   | `/auth/email-verification/request` | Bearer | emails a fresh verification link (204, rate limited) |
| POST   | `/auth/email-verification/confirm` | -           | consumes the emailed token, marks the address verified (204) |
| GET/PUT | `/auth/me/email-preferences` | Bearer      | whether the weekly and monthly report is emailed |
| POST   | `/auth/email/unsubscribe?token=` | signed token | one-click unsubscribe from report emails (204) |
| POST   | `/auth/login`                 | -           | rate-limited; generic 401 on any failure |
| POST   | `/auth/refresh`               | refresh cookie or body | rotates the opaque refresh token; reusing an old one revokes every session |
| POST   | `/auth/logout`                | -           | revokes a refresh token |
| GET    | `/auth/me`                    | Bearer JWT  | current user |
| POST   | `/auth/password-reset/request`| -           | rate-limited; always 204 |
| POST   | `/auth/password-reset/confirm`| -           | consumes single-use token |
| GET    | `/auth/google/login`          | -           | redirects to Google consent screen |
| GET    | `/auth/google/callback`       | -           | exchanges code, logs in/links/creates |
| POST   | `/auth/google/link-confirm`   | -           | completes linking an unverified-email Google identity |
| POST   | `/energy/ingest`              | X-Ingest-Token | simulator tick; 202 + normalized record |
| GET    | `/onboarding/homes`            | Bearer JWT  | list every home for this login |
| POST   | `/onboarding/homes`            | Bearer JWT  | add another home (first home is primary) |
| POST   | `/onboarding/homes/{id}/primary` | Bearer JWT | make this home the default for `/energy/me/*` |
| GET    | `/energy/me/homes`             | Bearer JWT  | same home list as `/onboarding/homes` |
| GET    | `/energy/me/live`             | Bearer JWT  | live snapshot for the primary home (`?household_id=` to pick another) |
| GET    | `/energy/me/daily`            | Bearer JWT  | daily kWh totals for the caller's household |
| GET    | `/energy/me/profile`          | Bearer JWT  | simulator knobs derived from onboarding |
| GET    | `/energy/onboarding-profiles` | X-Ingest-Token | all completed homes (simulator discovery) |
| GET    | `/energy/{id}/live`          | Bearer JWT  | dashboard snapshot; household must belong to the caller |
| GET    | `/energy/{id}/battery`       | Bearer JWT  | latest battery status |
| GET    | `/energy/{id}/grid`           | Bearer JWT  | latest grid status |
| GET    | `/energy/{id}/devices`        | Bearer JWT  | latest appliance readings |
| GET    | `/energy/{id}/weather`       | Bearer JWT  | weather used for the latest tick |
| GET    | `/energy/{id}/history`        | Bearer JWT  | recent ticks |
| GET    | `/energy/{id}/daily`          | Bearer JWT  | daily kWh totals (`?date=YYYY-MM-DD`) |
| GET    | `/energy/{id}/hourly`         | Bearer JWT  | 24 hourly kWh buckets for one date |
| GET    | `/energy/{id}/profile`        | JWT or X-Ingest-Token | onboarding → simulator knobs |
| GET    | `/assistant/status`           | Bearer JWT  | AI mode (`llm` / `deterministic`) and configured models |
| POST   | `/assistant/me/ask`           | Bearer JWT  | v1 energy Q&A for the primary home (answers only, no actions); rate-limited |
| POST   | `/assistant/{id}/ask`         | Bearer JWT  | same, for a home the caller owns |
| POST   | `/v2/assistant/me/ask`        | Bearer JWT  | supervisor + specialist agents, conversation memory (`conversation_id`); a device action returns a `proposal` |
| POST   | `/v2/assistant/me/ask/stream` | Bearer JWT  | same, as server-sent events (`status`, then `final`) |
| POST   | `/v2/assistant/{id}/ask[/stream]` | Bearer JWT | same, for a home the caller owns |
| POST   | `/assistant/actions/{id}/confirm` | Bearer JWT | user confirms (or declines) a proposed device action; only then is a command queued. Also `/reject`, `/cancel`, `GET /assistant/actions` |

### AI assistant

The assistant is not read-only. The Device Action agent can propose turning a device on or off; the proposal is checked
(owner, kill switch, critical device, battery reserve) and nothing is sent until the user confirms it
([ARCHITECTURE.md §4.4](../docs/ARCHITECTURE.md#44-device-action-always-user-confirmed)).

`/v2/assistant/...` runs a supervisor over Energy Insight, Knowledge and Device Action agents, with follow-up memory,
one regeneration when an answer's numbers are not in the facts, and streaming progress. `/assistant/...` (v1) stays live.
Design and operation: [docs/multi-agent/14-phase1-implementation.md](../docs/multi-agent/14-phase1-implementation.md) and
[15-phase2-implementation.md](../docs/multi-agent/15-phase2-implementation.md). v2 also has an input guard (prompt-injection score,
personal-data masking), per-user daily token budgets by plan tier, per-agent kill switches and a prompt registry; v1 has none of these.
Trajectory evals: `python -m app.agents_platform.evals`. Real-model v1/v2 parity with a hard cap on model calls:
`python -m app.agents_platform.evals.parity --help`.

Operators (Suryaa admins): `GET /v2/assistant/admin/platform`, `PUT|DELETE /v2/assistant/admin/flags/{flag}` (kill switches, no deploy),
`GET|PUT /v2/assistant/admin/users/{id}/tier` (move a user between `free` and `plus`).

Conversation history (**off** until `AI_HISTORY_STORE_ANSWERS=true`; masked, owner-only, retention `AI_HISTORY_RETENTION_DAYS`):
`GET /v2/assistant/conversations`, `.../export`, `.../{id}/messages`, `DELETE .../{id}` and `DELETE .../conversations`.
A request that runs out of time answers with what finished (marked partial, confidence capped at medium) instead of a 504.

Operating tools (all run from `backend/`; none calls a model unless stated):

```bash
python -m app.agents_platform.preflight --offline          # PASS/WARN/FAIL checklist for a real-model run; --ping --max-calls 1 makes ONE call
python -m app.agents_platform.evals.redteam                # nightly guard red-team, exit 1 below a category floor (CI: redteam-nightly)
python -m app.agents_platform.online.comparison            # recommend promote/hold/rollback for a canary prompt from sampled judge scores
python -m app.workers.judge_sampler --once                 # SPENDS REAL MODEL CALLS under hard caps; needs Redis and AI_JUDGE_LLM_MODEL
python -m app.agents_platform.evals.classifier --max-calls 30  # grey-zone classifier quality: prints the plan, sends nothing without --execute
python -m app.agents_platform.evals.rules --max-calls 40       # rule-drafting quality: same, dry run by default
PYTHONPATH=. python scripts/ingest_loadtest.py --timescale-url <scratch db> --rabbitmq-url <url>   # ingest throughput on real RabbitMQ and Timescale
TEST_GATEWAY=1 pytest tests/test_gateway_live.py           # starts a throwaway Traefik container from deploy/gateway and tests it
```

Budgets, online judging, the canary, push, history and erasure are configured in `.env.example`; how each works and where it stops is in
[docs/multi-agent/18-phase3-4-build-notes.md](../docs/multi-agent/18-phase3-4-build-notes.md) sections 12 to 14; every evaluation that needs a real model is in
[docs/multi-agent/19-real-model-runbook.md](../docs/multi-agent/19-real-model-runbook.md).

Set one provider key in `.env`. OpenRouter: `AI_LLM_PROVIDER=openrouter`,
`AI_LLM_MODEL=openai/gpt-4o-mini` (any OpenRouter model id), `OPENROUTER_API_KEY=...`.
Google also works (`google_genai`, `gemini-3.5-flash-lite`, `GOOGLE_API_KEY=...`). Without a key the
assistant still answers from deterministic analytics. Design:
[docs/ai_architecture.md](../docs/ai_architecture.md) · setup, evals and cost:
[docs/ai_implementation_report.md](../docs/ai_implementation_report.md).

```bash
curl -s -X POST localhost:8000/assistant/me/ask \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"question":"Should I run the geyser?"}'
```

Point the simulator at the API. With RabbitMQ or `--from-onboarding` and no `--household-id`, it loads **every** completed home so `/energy/me/live` works from the login token alone:

```bash
python -m simulator.main --rabbitmq-url amqp://volta:volta@localhost:5672/volta \
  --weather-mode live --dashboard --quiet
```

One home only:

```bash
python -m simulator.main --from-onboarding --household-id home_abc123def456 \
  --ingest-url http://127.0.0.1:8000 --ingest-token dev-ingest-token \
  --weather-mode fallback --ticks 5 --speed 0
```

All errors use the shape:

```json
{"success": false, "error": {"code": "invalid_credentials", "message": "Incorrect email or password"}}
```

## Security trade-offs (please review)

- **HS256 vs RS256 for JWT**: chose **HS256** (single shared secret) since
  this service is both the issuer and the only verifier of its own tokens -
  there's no third-party service that needs to verify tokens with a public
  key. RS256 would only pay off once other services need to verify tokens
  without holding the signing secret. Switching later just means changing
  `JWT_ALGORITHM` and using a key pair instead of `JWT_SECRET_KEY`.
- **`python-jose` vs `PyJWT`**: chose **PyJWT** - `python-jose` has had
  unpatched CVEs and is effectively unmaintained; PyJWT is the actively
  maintained standard and also gives us `PyJWKClient` for verifying Google's
  RS256-signed ID tokens against their published JWKS.
- **Refresh token reuse detection**: if a refresh token is used after it's
  already been rotated/revoked, we revoke *all* active refresh tokens for
  that user (not just the one reused). This is a deliberate "assume breach"
  stance - a small UX cost (forces re-login everywhere) for a real security
  win if a token was stolen.
- **OAuth email-verification gate**: Google's `email_verified` claim is
  trusted for auto-linking, but if false, we never silently attach a Google
  identity to an existing password account - we require the user to prove
  they hold the existing password first (`/auth/google/link-confirm`). This
  avoids a known account-takeover vector (attacker registers an
  unverified-email Google account matching a victim's email).
- **State cookie for CSRF, not server-side session storage**: the OAuth
  `state` parameter is stored in a short-lived `httponly` cookie rather than
  a server-side store, so the auth service can stay stateless (no session
  table) while still preventing CSRF on the callback. Trade-off: if a user
  starts the flow on one device/browser and completes it on another, it
  will fail closed (safe default, not a security compromise).
- **SQLite for tests vs a real Postgres test DB**: models use a portable
  `GUID` type so the full test suite runs fast against in-memory SQLite with
  zero external dependencies. This is a deliberate deviation from "always
  test against the production DB engine" for velocity; if you want to also
  run the suite against real Postgres, point `DATABASE_URL`/`TEST_DATABASE_URL`
  at `volta_auth_test` and adapt `conftest.py`'s engine - the SQL used here
  (via the ORM) doesn't rely on any Postgres-only feature, so this is a
  reasonably safe trade-off for this schema.
- **Rate limiting is in-memory (slowapi default)**: fine for a single
  process, but won't share state across multiple app instances behind a load
  balancer. For multi-instance deployments, back slowapi with Redis.

## Not implemented (explicitly out of scope per request)

- Enforcing email verification: verification emails and the confirm endpoint exist, but an unverified address can still log in
  (a product decision, tracker Y19).
- Docker/docker-compose (explicitly skipped per request).

## Email

Password reset and change, welcome and address verification, critical alerts, a rule's "email me" action and the weekly and monthly
report are all sent by one queue and one worker (`docker compose up -d email-worker`). Email is off until a provider is set. See
[docs/multi-agent/22-email.md](../docs/multi-agent/22-email.md) for the provider choice, the credentials you need and the operations notes.

```bash
python -m app.modules.mail status                          # what is configured (never prints a key)
python -m app.modules.mail send-test --to you@example.com  # one real message through the configured provider
```
