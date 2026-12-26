# Volta.ai frontend

The **React SPA in `src/` is the product UI**: marketing pages, sign-up and
onboarding, and the signed-in app. The HTML files in `public/` are small
developer probes for testing the API in a browser. They are not the product.
**Do not change the API contract to suit the probes.**

System overview: [docs/ARCHITECTURE.md](../docs/ARCHITECTURE.md) (section 10 covers the frontend).

## Run it

```bash
cd frontend
npm install
npm run dev         # http://localhost:5173, proxies /api to the backend
npm run build       # typecheck + production build to dist/
npm run preview     # serve dist/ with the same /api proxy
npm run typecheck
npm run lint
npm run test        # vitest, 41 test files (src/**/*.test.ts)
```

The backend must be running on :8000 (see the repo README Quick start).

| Setting | Default | What it does |
|---|---|---|
| `VITE_API_BASE_URL` | `/api` | Prefix for every API call and the live WebSocket (`src/api/http.ts`) |
| `VITE_PLAN_TIERS_ENABLED` | unset (off) | `true` shows paid plan tiers: the `/pricing` page and its nav link. Off until plans are decided (tracker Y-07); pair with the backend's `PLAN_TIERS_ENABLED` (`src/lib/features.ts`) |
| `API_PROXY_TARGET` | `http://localhost:8000` | Where the dev and preview servers send `/api` (prefix stripped, WebSocket included) |

There is no frontend container yet. In development the app runs only through `npm run dev`.

## Stack

| Concern | Choice |
|---|---|
| Routing | React Router 7 data router, every page lazy-loaded (`src/app/router.tsx`) with auth, onboarding and admin guards |
| Client state | Redux Toolkit slices: `auth` (access token in memory only), `household` (selected home), `suryaa` (chat thread), `ui`, `theme`, `story` |
| Server state | TanStack Query with one key factory (`src/api/queryKeys.ts`); live readings pushed into the cache from `WS /ws/energy` |
| Auth | httpOnly refresh cookie (`X-Auth-Transport: cookie`), silent refresh on load, one refresh at a time across tabs. See [docs/auth.md](../docs/auth.md) |
| Homes | Several homes per user. The selected home is kept in localStorage and sent as `household_id` on every call |
| Forms | react-hook-form + zod |
| 3D | three + React Three Fiber, landing page only, lazy chunk |
| Styling | Tailwind v4, tokens in `src/styles/index.css` (dark/light via `data-theme`) |

There is no mock data: every screen calls the real API.

## Features

Routes are in `src/app/router.tsx`.

| Area | Routes | Code |
|---|---|---|
| Marketing | `/`, `/how-it-works`, `/suryaa`, `/safety`, `/installers`, `/pricing`, `/contact` | `features/landing`, `features/marketing`, `features/support`, `content/` |
| Auth | `/login`, `/register`, `/forgot-password`, `/reset-password`, `/verify-email`, `/auth/callback` | `pages/auth`, `features/auth` |
| Onboarding | `/onboarding/:step?` (6 steps; `?new=1` adds another home) | `pages/onboarding`, `features/onboarding` |
| Overview | `/app` | `features/energy` |
| Live flow | `/app/flow` | `features/liveflow`, `features/energy` |
| Suryaa chat | `/app/suryaa` (also a chat widget on app pages) | `features/suryaa` |
| Insights / forecast | `/app/insights` | `features/insights` |
| Bills and what-if | `/app/bills`, `/app/bills/what-if` | `features/billing`, `lib/whatIf.ts` |
| Recommendations | `/app/recommendations` | `features/recommendations` |
| Automation | `/app/automation`, `/app/automation/new` | `features/automation` |
| Alerts and outages | `/app/alerts`, `/app/alerts/outage` | `features/alerts` |
| Reports | `/app/reports` | `features/reports` |
| Documents | `/app/documents` | `features/documents` |
| Settings | `/app/settings` (profile and home), `tariff`, `notifications`, `access` (privacy and data) | `pages/app/settings`, `features/settings` |
| Admin | `/app/admin` (admins only) | `features/admin` |

```
src/
├── api/         http client, error envelope, SSE parser, WebSocket URL, typed endpoints, query keys
├── app/         store, router, query client, route error page
├── features/    one folder per area above, plus household, theme, ui, story
├── pages/       auth/, onboarding/, app/ (one file per screen), app/settings/
├── layouts/     AppShell (sidebar, top bar, mobile tab bar), AuthLayout
├── components/  ui/, app/ (cards, fields, states, modal), charts/, motion/
├── content/     marketing and auth copy
├── hooks/, lib/ small shared helpers (dates, formatting, downloads, what-if maths)
└── styles/      Tailwind entry and design tokens
```

Vite's `publicDir` is `static/`, so the probe pages in `public/` are not bundled.

## Developer probes (`public/`)

Plain HTML pages for checking the API by hand. They are served outside
production only (`backend/app/webui.py` returns 404 when `ENVIRONMENT=production`).

| File | Open at | What it is for |
|---|---|---|
| `energy-console.html` | http://127.0.0.1:8000/ui/energy (also `/ui`, and `:8765/energy`) | Log in and call the energy API: live + WebSocket, history, daily, hourly, profile, battery, grid, devices, weather, raw JSON |
| `suryaa-memory.html` | http://127.0.0.1:8000/ui/memory (also `/ui/suryaa-memory.html`) | "What Suryaa remembers": list, add, edit, delete and export the facts saved for the signed-in user's home |
| `suryaa-dashboard.html` | http://127.0.0.1:8765 (simulator `--dashboard`) | Simulator debug dashboard. Add `?source=backend&token=<access_token>` to read the backend WebSocket instead of the generator |
| `suryaa_demo.html` | open the file directly | Old onboarding walkthrough, no server needed |

Served from :8000 the console and memory page are same-origin with the API, so
there is no CORS setup. `./scripts/dev-url.sh` prints a console URL with a fresh
access token (about 15 minutes); the local test user lives in
`scripts/dev-credentials.env` (gitignored).
