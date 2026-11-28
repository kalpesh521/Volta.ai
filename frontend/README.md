# Volta.ai frontend

Two things live here:

1. **The React app** (`src/`): Vite, React 19, TypeScript. It starts with the
   marketing landing page and its WebGL scroll story.
2. **Static HTML probes** (`public/`): served by FastAPI so backend and AI work
   can be tested in a browser. The React app will replace them. **Do not
   change the API contract to suit this HTML.**

## React app

```bash
cd frontend
npm install
npm run dev         # http://localhost:5173
npm run build       # typecheck + production build to dist/
npm run lint
npm run test        # vitest (scene timeline, what-if maths)
```

Set `VITE_API_BASE_URL` to point API calls at the backend (default: same origin).

| Concern | Choice |
|---|---|
| Routing | React Router 7 data router, every page lazy-loaded (`src/app/router.tsx`) with auth, onboarding and admin guards |
| Client/UI state | Redux Toolkit slices: `auth` (access token in memory only), `household`, `suryaa` (chat thread), `ui`, `theme`, `story` |
| Server state | TanStack Query with a central key factory (`src/api/queryKeys.ts`); live energy pushed into the cache from `WS /ws/energy` |
| Auth | httpOnly refresh cookie (`X-Auth-Transport: cookie`), silent refresh on boot, single-flight refresh serialised across tabs |
| Forms | react-hook-form + zod |
| 3D | three + React Three Fiber, landing only, lazy chunk |
| Styling | Tailwind v4, tokens in `src/styles/index.css` (dark/light via `data-theme`) |

```
src/
├── api/            http client, error envelope, SSE parser, WebSocket URL, typed endpoints, query keys
├── app/            store, router, query client
├── features/       auth, onboarding, energy, suryaa, automation, alerts, reports, documents, settings, admin, landing
├── pages/          auth/, onboarding/, app/ (one file per screen), app/settings/
├── layouts/        AppShell (sidebar + top bar + mobile tab bar), AuthLayout
├── components/     ui/ (buttons, icons), app/ (cards, fields, states, modal), charts/
├── mocks/          sample data for screens without an API (see docs/frontend-api-integration-report.md)
```

The dev and preview servers proxy `/api` to `API_PROXY_TARGET` (default `http://localhost:8000`).

Vite's `publicDir` is `static/` so the probe pages in `public/` are not bundled.

## Static probes

```
frontend/
├── public/
│   ├── energy-console.html     Temporary energy API tester
│   ├── suryaa-dashboard.html   Live home-energy UI (simulator)
│   └── suryaa_demo.html        Onboarding / demo walkthrough
└── docs.txt
```

---

## Now vs React later

| Now | Later |
|---|---|
| One HTML file, no build step | React SPA |
| Talks to `/auth/login`, `/energy/me/*`, `/ws/energy` | Same JSON and WebSocket |
| Served by FastAPI on **`:8000`** (same origin as the API) | React still calls `:8000` (or a reverse proxy) |
| Simulator `:8765` stays a generator debug UI | Unchanged |

APIs are the product. HTML is only a probe.

The console is **not served** when `ENVIRONMENT=production`
(`backend/app/webui.py` returns 404).

---

## Energy console (use this while building backend / AI)

Same origin as FastAPI — login, REST, and WebSocket **without CORS**.
This is the page to use for energy-module checks (not port `8766`).

```text
http://127.0.0.1:8000/ui/energy
```

Aliases (same file): `/ui`, `/ui/energy-console.html`.

Also served on the simulator HTML port (after the simulator process is
started with the current code):

```text
http://127.0.0.1:8765/energy
```

Prefer **`:8000/ui/energy`**. Opening `:8766` used to 403 the WebSocket
because that origin was not trusted.

### Open it

1. Start the stack (`./scripts/dev-up.sh` from the repo root), **or** at
   least `uvicorn main:app --reload` from `backend/`.
2. Either:
   - Open `/ui/energy` and log in (email + password), or
   - Print a URL with a fresh access token (~15 min):

```bash
./scripts/dev-url.sh
```

That prints `http://127.0.0.1:8000/ui/energy?token=<access_token>`.

Local test user lives in `scripts/dev-credentials.env` (gitignored).

### What it calls

| Tab | Backend |
|---|---|
| Live + WS | `GET /energy/me/live` then `WS /ws/energy` |
| History | `GET /energy/me/history` |
| Daily | `GET /energy/me/daily` |
| Hourly | `GET /energy/me/hourly` |
| Profile | `GET /energy/me/profile` |
| Battery / grid / devices / weather | `GET /energy/{id}/battery` (and `/grid`, `/devices`, `/weather`) |
| Raw JSON | last payload for debugging |

The home dropdown is `GET /energy/me/homes`. Omit `household_id` on `/me/*`
to use the primary completed home from the JWT. Do not put `home_001` in
the URL.

Live solar **0.00 kW** after sunset is expected when `--weather-mode live`
is on. Load, SOC, and battery status should still tick.

### Code

| Piece | Path |
|---|---|
| HTML | `frontend/public/energy-console.html` |
| FastAPI routes | `backend/app/webui.py` (`GET /ui`, `/ui/energy`) |
| Wired in | `backend/app/main.py` |
| Simulator alias | `simulator/dashboard/server.py` (`/energy`) |

When the page is served from `:8000`, `fetch` and WebSocket are same-origin.
When it is served from `:8765`, the script calls `http://127.0.0.1:8000`.

---

## Simulator live dashboard

Generator SSE (no login) — debug ticks only, not the product path:

```text
http://127.0.0.1:8765
```

Product WebSocket (JWT, ingest pipeline must be running):

```text
http://127.0.0.1:8765/?source=backend&token=<access_token>
```

Served by `python -m simulator.main --dashboard` from the **repo root**.
File: `public/suryaa-dashboard.html`.

---

## Onboarding demo

Open `public/suryaa_demo.html` directly in a browser (no server required).
