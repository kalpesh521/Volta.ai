# Volta.ai

Monorepo for the Suryaa / Volta solar-home product: FastAPI backend, React web app, and a standalone telemetry simulator.

```
volta.ai/
├── backend/          FastAPI API (auth, onboarding, energy, AI assistant) — PostgreSQL + Alembic
├── frontend/         React 19 + Vite web app (landing, login, onboarding, dashboard); public/ = old HTML probes
├── simulator/        Standalone solar-home telemetry generator
├── scripts/          dev-up / dev-down / dev-status helpers
└── docs/             Design, API and integration notes
```

Each package has its own README, dependencies, and virtualenv. They do not share a runtime.

**Project status:** [docs/PROJECT_TRACKER.md](docs/PROJECT_TRACKER.md): what is done, in progress, open bugs, next tasks and decisions waiting on the owner.

**Architecture and workflows:** [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) covers services, data stores, every end-to-end flow, the Suryaa AI pipeline and the known gaps.

## Quick start (local development)

Prerequisites: Docker, Node 20.19+, Python 3.12.

**1. One-time setup**

```bash
cp backend/.env.example backend/.env        # set JWT_SECRET_KEY and an LLM key; keep FRONTEND_URL=http://localhost:5173
cd frontend && npm install && cd ..
```

**2. Start the backend stack** (databases, queues, API, workers, simulator)

```bash
docker compose up -d --build --wait         # --build picks up your latest backend code
docker compose ps                           # every service should be "running" / "healthy"
```

**3. Start the web app**

```bash
cd frontend
npm run dev                                 # http://localhost:5173
```

The web app calls the API through its own `/api` proxy (to `http://localhost:8000`), so login cookies work without CORS setup.
Open http://localhost:5173, click **Get started**, create an account, finish onboarding, and the dashboard fills with live
simulator data.
To use a real inverter instead, open **Settings → Solar system connection**, test and save it; the dashboard badge changes
from "Demo data" to "Live from …" ([docs/inverter-connectors.md](docs/inverter-connectors.md)).

**Contact form emails.** `POST /support/contact` stores every message in `support_requests` (created by the `migrate`
service on `docker compose up`). To have new requests emailed to your team, set `SUPPORT_INBOX_EMAIL` in `backend/.env`
along with an email provider (`EMAIL_PROVIDER`, `RESEND_API_KEY` or `SENDGRID_API_KEY`), then restart the API.

**4. Stop**

```bash
# Ctrl+C in the frontend terminal, then:
docker compose stop                         # keeps all data. `docker compose down -v` WIPES databases.
```

| What | URL |
|---|---|
| Web app | http://localhost:5173 |
| Contact / help page | http://localhost:5173/contact |
| API docs | http://127.0.0.1:8000/docs |
| API health | http://127.0.0.1:8000/health and `/ready` |
| Simulator dashboard | http://127.0.0.1:8765 |
| RabbitMQ UI | http://127.0.0.1:15672 (volta / volta) |

### Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `container volta-api-1 is unhealthy` / `dependency api failed to start` | The `ambient` worker starts first and holds long reads on `telemetry_ticks`, so the API's startup schema check waits on a table lock. Start the API first: `docker compose stop ambient && docker compose up -d --wait api && docker compose start ambient`. Logs: `docker compose logs -f api`. |
| Changed `backend/.env` but nothing changed (e.g. AI still fails after adding a key) | Containers read `.env` only when created. Recreate them (no rebuild needed): `docker compose stop ambient && docker compose up -d --force-recreate --no-deps --wait api && docker compose up -d --force-recreate --no-deps ambient automation-worker`. Code changes instead need `docker compose up -d --build --wait`. |
| Alerts never appear on their own, only after **Check now** | The `alert-worker` service is not running (new on 2026-12-06): `docker compose up -d --build --wait`, then `docker compose logs -f alert-worker`. |
| No weekly report email | The `reporter-scheduler` service is not running (new on 2026-12-08; before it, nothing ran the reporter): `docker compose up -d --build --wait`, then `docker compose logs -f reporter-scheduler`. Reports appear within an hour after Sunday midnight IST. Also check Settings → Notifications → report emails is on, and that `EMAIL_PROVIDER` is set. |
| A screen errors right after updating the code | New database migrations (2026-12-06 added five) run in the `migrate` service on `docker compose up -d --build --wait`. Check `docker compose logs migrate`. |
| `No module named app.workers.…` in a container | The image is older than the code. Rebuild: `docker compose up -d --build --wait`. |
| Port already in use (8000, 5173, …) | Stop the other process, or set `API_PORT=8010` in a root `.env` and `API_PROXY_TARGET=http://localhost:8010` in `frontend/.env.local`. |
| Login works but the session is lost on reload | Check `AUTH_COOKIE_PATH=/api/auth` in `backend/.env` and open the app on `localhost:5173`, not `127.0.0.1`. |
| Dashboard shows "Waiting for data" | The simulator is not sending ticks: `docker compose logs -f simulator ingest-worker`. |
| A home with a real inverter shows no new data | `docker compose logs -f connector-worker`. Settings → Solar system connection shows the last error. A Fronius on a LAN address is refused unless `CONNECTOR_ALLOW_PRIVATE_HOSTS=true` (self-hosted only); production also needs `CONNECTOR_SECRET_KEY`. |

`./scripts/dev-up.sh` is the older flow that runs uvicorn, the ingest worker and the simulator from your local venvs. Don't use it
while the Docker `api` service is running: both want port 8000. It starts no other workers, so device commands stay
"waiting" (no device-worker), and automations, alerts, recommendations, reports and emails don't run: use Docker for those.

## MCP server for external AI agents (optional, off by default)

Lets an MCP client (Claude Desktop, an installer's agent) read one home's energy data and documents and **propose** a
device action, which only the user can confirm in the app. A provenance gate blocks actions that come from instructions
inside a document. Design, results and limits: [docs/multi-agent/23-mcp-server.md](docs/multi-agent/23-mcp-server.md).

```bash
# 1. backend/.env: MCP_ENABLED=true   (then rebuild: the image needs the new `mcp` package)
docker compose up -d --build --wait
# 2. smoke test with plain curl (an account that finished onboarding)
EMAIL=you@example.com PASSWORD='your-password' ./scripts/mcp-smoke.sh
```

Proposals from an MCP client appear in the app under **Device actions** (`/app/actions`, plus a badge in the top bar)
with who asked and the gate's warning; confirm or reject them there within 2 minutes. Real device switching also needs
`DEVICE_CONTROL_ENABLED=true` and `DEVICE_KILL_SWITCH=false` in `backend/.env`.

**Connecting an AI app (OAuth sign-in).** Add `http://localhost:8000/mcp` as a custom MCP server or connector, for example
`claude mcp add --transport http volta http://localhost:8000/mcp`. Apps that support MCP sign-in (Claude Code, VS Code,
Cursor, and claude.ai/ChatGPT once the server has a public HTTPS address) open **Sign in to Volta**: log in, pick one
home, choose permissions, Allow. They get 15-minute tokens that refresh by themselves. Manage connected apps, disconnect
them (immediately) and see every tool call under **Settings → AI apps** (`/app/settings/ai-apps`). Developer tokens for
apps without sign-in are on the same page, under Advanced. Every tool call is audited (`mcp_tool_calls`, 90 days).

Tests: `cd backend && MCP_ENABLED=false ./venv/bin/python -m pytest tests/test_mcp_*.py -q` (the suites build their own
app, so `MCP_ENABLED` must be false for the "not mounted" test); gate eval: `./venv/bin/python -m app.mcp_server.evals`.

### Bill photos and scanned PDFs (OCR)

**Bills & documents** (`/app/documents`, one page for bills, warranties and manuals; `/app/bills` redirects there) accepts PDF, TXT/Markdown and **photos (JPG, PNG, WebP)**. Photos and scanned PDF pages are read with
local Tesseract OCR (English, Hindi, Marathi) inside the backend container, so bills never leave your server. Photo
metadata (including GPS) is removed before storage; low-confidence text is flagged; unreadable images are refused with a
clear message. Settings: `KNOWLEDGE_OCR_*` in `backend/.env.example`. Running the API outside Docker needs the
`tesseract-ocr` package (plus `tesseract-ocr-hin`, `tesseract-ocr-mar`); without it photos get a 503 and PDFs still work.

## Run everything with Docker (one command)

```bash
cp backend/.env.example backend/.env   # once; set JWT_SECRET_KEY and OPENROUTER_API_KEY
docker compose up -d --build --wait    # build, start in dependency order, wait until healthy
docker compose ps
docker compose down                    # stop, keep data   (down -v wipes all data)
```

| Service | What | Host URL (127.0.0.1 only) |
|---|---|---|
| `postgres` | auth / onboarding / knowledge DB (pgvector) | `:5434` |
| `timescaledb`, `redis`, `rabbitmq` | telemetry history, live snapshot, queue | `:5433`, `:6379`, `:5672` / UI `:15672` |
| `migrate` | one-shot `alembic upgrade head` | n/a |
| `api` | FastAPI | http://127.0.0.1:8000/docs, `/ui/energy` |
| `ingest-worker`, `device-worker` | RabbitMQ consumers | n/a |
| `connector-worker` | Polls real inverters (SolarEdge, Fronius) for homes that connected one in Settings → Solar system connection, and publishes their readings like the simulator does. Homes without a connection stay on the simulator ("Demo data"). See [docs/inverter-connectors.md](docs/inverter-connectors.md) | n/a |
| `alert-worker` | Checks every home's alerts once a minute (power cut, battery low during a cut, voltage or frequency out of range, inverter offline in daylight, low solar, daily underperformance) and releases emails held by quiet hours. Keep one replica | n/a |
| `reporter-scheduler` | Weekly and monthly reports: every hour it builds the last complete week (Mon–Sun) and month in IST for each home that has none yet, and emails each new report once (unless the user turned report emails off). A stack that was down catches up on start. Keep one replica | n/a |
| `automation-worker` | Watches approved rules and notifies with a ready action; also expires rules left waiting for approval for over 24 h | n/a |
| `email-worker` | Celery worker that sends every email (password reset, verification, alerts, reports). Needs a provider key in `backend/.env`; see [docs/multi-agent/22-email.md](docs/multi-agent/22-email.md) | n/a |
| `simulator` | telemetry generator + dashboard | http://127.0.0.1:8765 |

Hostnames inside the stack override anything in `backend/.env`, so that file only needs secrets and AI keys.
Ports, passwords and `APP_ENV` can be overridden through a root `.env` (see `.env.example`).
If a port is taken, set e.g. `API_PORT=8010`. Logs: `docker compose logs -f api`.

## Telemetry infra (local, without Docker for the apps)

RabbitMQ, TimescaleDB, and Redis run in Docker. Neon stays the auth database.

```bash
docker compose up -d
```

- RabbitMQ AMQP: `amqp://volta:volta@localhost:5672/volta`
- RabbitMQ UI: http://127.0.0.1:15672 (volta / volta)
- TimescaleDB: `localhost:5433` database `volta_ts`
- Redis: `localhost:6379`

Ingest worker (from `backend/`, after compose is up):

```bash
python -m app.workers.ingest
```

Live dashboard over backend WebSocket (API + worker + simulator running).
The login token is enough — the API binds it to the user's primary home:

```text
http://127.0.0.1:8765/?source=backend&token=ACCESS_JWT
```

Optional `&household=home_…` switches to a non-primary home. Do not put `home_001` in the URL.

## Backend

```bash
cd backend
python3.12 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # then set DATABASE_URL and JWT_SECRET_KEY
alembic upgrade head
uvicorn main:app --reload
```

API docs: http://localhost:8000/docs  
Health: http://localhost:8000/health

```bash
pytest -v
```

AI assistant (read-only, LangChain + LangGraph): add one LLM key to `backend/.env`
(cheapest: `GOOGLE_API_KEY` with `gemini-3.5-flash-lite`), then `POST /assistant/me/ask`.
See [docs/ai_implementation_report.md](docs/ai_implementation_report.md).

## Simulator

Run from the **repository root** so `python -m simulator.main` can import the package:

```bash
python3.12 -m venv simulator/.venv
source simulator/.venv/bin/activate
pip install -r simulator/requirements.txt
python -m simulator.main --dashboard --weather-mode live
```

Dashboard: http://127.0.0.1:8765

## Frontend

React app in `frontend/src` (see [frontend/README.md](frontend/README.md)):

```bash
cd frontend
npm install
npm run dev        # http://localhost:5173 (proxies /api to http://localhost:8000)
npm run build      # typecheck + production build
npm run lint
npm run test
```

Which screens use live APIs and which still show sample data: [docs/frontend-api-integration-report.md](docs/frontend-api-integration-report.md).
The old static probes stay in `frontend/public/` and are served by the API at `/ui/energy`.
