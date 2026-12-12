# Simulator

Standalone solar-home telemetry generator for Suryaa. One tick composes weather, PV, load, battery, and grid. Night solar is zero. Charge and discharge are separate kW fields.

| | |
|---|---|
| **Project** | Suryaa telemetry simulator |
| **Stack** | Python 3.10+ (3.12 recommended) · Pydantic v2 · pydantic-settings · httpx |
| **Dashboard** | Stdlib HTTP + SSE — **not FastAPI** |
| **Tests** | pytest + pytest-asyncio (96 tests) |

> **What it is not.** It has no database and never touches Redis, Postgres or Timescale. It talks to the backend in three ways only: it reads home profiles over HTTP, publishes readings to RabbitMQ, and reads device commands from RabbitMQ. The backend's ingest worker does the storing.

**Sister docs:** [Architecture §11](./ARCHITECTURE.md#11-simulator) · [Auth](./auth.md) · [Onboarding](./onboarding.md) · [Telemetry ingest](./telemetry_ingest.md) · [Docs hub](./README.md)

---

## On this page

0. [Running with the backend](#0-running-with-the-backend)
1. [Memory map](#1-memory-map)
2. [What we built](#2-what-we-built)
3. [Records](#3-records)
4. [CLI + dashboard APIs](#4-cli--dashboard-apis)
5. [Code workflows](#5-code-workflows)
6. [Energy + solar rules](#6-energy--solar-rules)
7. [Security / ops](#7-security--ops)
8. [Config](#8-config)
9. [Testing](#9-testing)
10. [Trade-offs](#10-trade-offs)
11. [Elevator pitch](#11-elevator-pitch)
12. [Cheat sheet](#12-cheat-sheet)

---

## Run

From the **repository root** (not from inside `simulator/`):

```bash
source simulator/.venv/bin/activate
python -m simulator.main --dashboard --weather-mode live
```

In Docker it runs as the compose `simulator` service (`--dashboard`, RabbitMQ on, homes from the API).

---

## 0. Running with the backend

How the simulator fits the product path (see [ARCHITECTURE.md §4.2](./ARCHITECTURE.md#42-live-telemetry)):

| Piece | How it works |
|---|---|
| **Homes** | When publishing (RabbitMQ or HTTP ingest URL set) or with `--from-onboarding`, it loads completed homes from `GET /energy/onboarding-profiles` (header `X-Ingest-Token`). With `--household-id` it loads only `GET /energy/{id}/profile`. API base: `--api-url` / `BACKEND_URL`, else `--ingest-url`, else `http://127.0.0.1:8000`, then `:8001`. If no profile can be loaded it runs the CLI/env home (with `--from-onboarding` it exits instead). |
| **Profile mapping** | `simulator/profile.py` copies the backend's profile onto the config: PV kWp, inverter, battery (capacity, usable, reserve, power), grid, zero export, system type, panel type (→ temperature coefficient), goal, tariff, export credit, meter type, location and the appliance list. |
| **Many homes** | One generator per home, all stepped each tick in one process. |
| **Live refresh** | In live-clock mode it asks the API again every 15 s: a **new** home gets a generator; an **edited** home (any change to its profile; the profile JSON is hashed) gets a rebuilt generator; a home that **disappeared** (deleted home or account) is stopped after its state is saved. Each add, update and remove is logged once. If the API cannot be reached nothing changes. A home started from CLI/env (no profile) is never stopped. |
| **Edit carry-over** | A rebuilt generator keeps the running state: energy totals, today counters, soiling and days since cleaning, device, building and command state, and the last tick (so events still fire). Battery SOC keeps its % but is held between the new reserve and 100 %; a removed battery reads 0, a newly added one starts at `INITIAL_BATTERY_SOC_PERCENT`. Randomness is a pure function of (seed, household id, time), so the timeline continues. |
| **Publishing** | `--rabbitmq-url` / `RABBITMQ_URL`: persistent JSON messages to exchange `telemetry`, routing key `telemetry.ingest`. A broker outage logs warnings and the loop keeps running. `--ingest-url` posts to `POST /energy/ingest` over HTTP instead (development only). |
| **Tracing** | Each message carries a fresh W3C `traceparent` (and `x-request-id`), so the backend's ingest span joins the trace (`TRACE_PROPAGATION_ENABLED`, `TRACE_SAMPLE_RATIO`). No spans are exported by the simulator itself. |
| **Device commands** | With RabbitMQ on, it also reads `simulator.device.commands` (exchange `device.commands`, key `device.command`) each tick. A command names a device type and `on`, `off`, `schedule` or `set_level` (needs `power_kw`), with optional `duration_minutes`. It overrides that device's power until it ends; the device never draws more than its rating. Bad messages are dropped. After applying or refusing a command it publishes an acknowledgement on routing key `device.result` (`applied`, `rejected` or `failed` with a reason code, the drawn `power_kw`, `applied_at`); the backend's device-worker records it, and fails a command that is not acknowledged within 30 s. |
| **Saved state** | Live runs save engine state to `data/state/<household_id>.json` every 30 s and on exit, and resume from it (`--fresh-state` ignores it). Backfills never use it. |


## 1. Memory map

### Tick flow

```
CLI / dashboard
     → TelemetryGenerator.step()          compose one reading
          → scenario_for_day              fixed scenario or `auto` daily mix
          → WeatherClient                 Open-Meteo or synthetic climate, enriched
          → SolarGenerator                POA + cell temp + soiling + inverter
          → LoadGenerator + DeviceEngine  occupancy, untracked loads, appliances
          → grid state + goal policy      outages, volt-watt cap, ToU, reserve
          → energy_balance.dispatch       solar → batt → grid (+ grid→batt)
          → BatteryEngine / GridEngine    taper, thermal, SOH / voltage, tariff
          → validate_energy_balance       never stops the generator
          → events + active_conditions + daily KPIs
     → stdout JSONL (rotated) + live_bus SSE + dashboard HTML + saved state
```

```mermaid
flowchart TD
  CLI[CLI / dashboard] --> STEP[TelemetryGenerator.step]
  STEP --> W[WeatherClient]
  STEP --> PV[SolarGenerator]
  STEP --> LD[LoadGenerator + DeviceEngine]
  STEP --> BAL[energy_balance.dispatch]
  BAL --> BAT[BatteryEngine]
  BAL --> GRD[GridEngine]
  STEP --> VAL[validate_energy_balance]
  VAL --> OUT[JSONL + SSE + HTML]
```

| Layer | Job |
|---|---|
| `config.py` | Env + device catalog + scenarios |
| `models.py` | Pydantic records (`extra="allow"` so fields can grow) |
| `engines/` | One concern each: solar, load, battery, grid, devices |
| `dashboard/` | Stdlib HTTP server, not FastAPI |

### Folder map

```
volta.ai/
  backend/                      FastAPI auth / onboarding (separate)
  frontend/public/
    suryaa-dashboard.html       Live UI (dark teal / sun-gold)
  simulator/                    THIS PACKAGE
    main.py                     CLI + live clock loop
    __main__.py                 python -m simulator
    config.py                   SimulatorConfig + DEFAULT_DEVICE_CATALOG
    scenarios.py                Scenario registry + season-aware `auto` mix
    models.py                   Weather / Location / Device / Telemetry
    profile.py                  Backend onboarding profile → SimulatorConfig (+ fingerprint)
    tracing.py                  W3C traceparent for each published tick
    clients/weather.py          Open-Meteo fetch + cache + enrichment + fallback
    clients/geocoding.py        City search + GPS coords → timezone
    clients/profile.py          GET /energy/onboarding-profiles and /energy/{id}/profile
    clients/rabbitmq.py         Publish ticks to RabbitMQ
    clients/ingest.py           HTTP POST /energy/ingest (dev only)
    clients/device_commands.py  Read device commands from RabbitMQ
    engines/randomness.py       Stateless seeded hashing (household / location seeds)
    engines/sun.py              NOAA sun position, clear sky, POA, cell temp
    engines/climate.py          Synthetic climate: daily regimes, rain, storms, fog
    engines/solar.py            PV: POA, temperature, soiling, ageing, inverter
    engines/load.py             Occupancy + untracked loads + appliances
    engines/device.py           Per-appliance behaviour (fridge, washer, geyser, AC, pump, EV)
    engines/battery.py          SOC/SOH, CC/CV taper, thermal model, faults
    engines/grid.py             Outages, voltage/frequency, volt-watt, tariff/cost
    engines/energy_balance.py   Dispatch order + AC-bus check
    telemetry_generator.py      One tick = all engines → TelemetryRecord + events
    dashboard/live_bus.py       Thread-safe latest + history for SSE
    dashboard/location_state.py Current home + stop flag
    dashboard/server.py         Serves HTML + /api/* + Stop shutdown
    data/telemetry.jsonl        Output (rotated at OUTPUT_MAX_MB)
    data/state/<home>.json      Saved engine state for live runs
    tests/                      Contract, physics, household realism, device commands,
                                tracing and live profile refresh tests
    .env.example                Optional overrides
```

---

## 2. What we built

### Core generator

- Real-time solar home: weather, PV, load, battery, grid, devices
- One JSON object per interval on stdout + JSONL file
- Seeded randomness (`RANDOM_SEED`) so runs are repeatable
- Scenarios without rewriting engines
- Energy-balance warning **never kills the loop**

### Weather

- Open-Meteo forecast (no API key, CC BY 4.0)
- Fetch at startup + every `WEATHER_REFRESH_MINUTES` (default 30) — **not** on every telemetry tick
- Modes: `live` · `fallback` · `historical-style`
- API failure → cached hour, else deterministic Pune-climate fallback

### Location — keep both

1. **City search** — Open-Meteo Geocoding (CLI `--location`, dashboard search)
2. **Browser GPS** — `navigator.geolocation` → POST coords; `timezone=auto`

Default home: Pimpri-Chinchwad, lat `18.6298`, lon `73.7997`, `Asia/Kolkata`.

### Live dashboard

- `--dashboard` serves `frontend/public/suryaa-dashboard.html` at [http://127.0.0.1:8765](http://127.0.0.1:8765)
- SSE `/api/stream`; defaults to live clock, 1 reading per real second
- Search city, My location, Stop (kills the process = Ctrl+C from the UI)

---

## 3. Records

There is **no database**. State is in-memory engines, append-only JSONL, and a small saved-state file per home (`data/state/<household_id>.json`).

### `WeatherRecord`

`temperature_c`, `humidity`, `cloud_cover`, `precipitation`, `wind`, shortwave / direct / diffuse radiation (W/m²), `weather_code`, `sunrise`, `sunset`, `source`, `data_quality`.

### `LocationRecord`

`name`, `lat`, `lon`, `timezone`, `country`, `elevation`, `source`  
(`open-meteo-geocoding` · `browser-gps` · `config` · `fallback`)

### `DeviceReading`

`device_id`, `device_name`, `device_type`, `rated_power_kw`, `current_state`, `current_power_kw`, `energy_interval_kwh`, `critical`, `controllable`, `device_priority`, `operating_mode`, `energy_today_kwh`, `runtime_today_minutes`.

### `EnergyFlows`

`solar_to_home` / `solar_to_battery` / `solar_to_grid`  
`battery_to_home` / `grid_to_home` / `unserved_load`  
`solar_curtailed_kw`  
`grid_to_battery_kw` — grid charging when the goal asks for it (`preserve_backup`, or `minimize_bill` off-peak) and `battery_can_charge_from_grid`

### Diagnostic fields (unused by the app)

Grep of `backend/app` and `frontend/src` (exact field names, 2026-12-05) finds
no reader for these fields. They are kept as simulator diagnostics and AI
ground truth; the coordinator decides later whether to drop any. (A backend
that stores the raw JSON keeps them, it just does not read them by name.)

- Top level: `simulation_time`, `wall_clock_time`, `scenario_description`, `active_conditions`,
  `solar_potential_kw`, `solar_dc_power_kw`, `solar_clipped_kw`, `solar_peak_today_kw`,
  `poa_irradiance_wm2`, `pv_cell_temperature_c`, `pv_temperature_loss_percent`,
  `pv_soiling_loss_percent`, `pv_shading_loss_percent`, `panel_days_since_cleaning`,
  `inverter_status`, `inverter_efficiency_percent`, `cloud_shadow`, `irradiance_source`,
  `home_load_served_kw`, `home_load_peak_today_kw`, `load_breakdown_kw`, `occupancy_level`,
  `indoor_temperature_c`, `shed_device_ids`, `battery_power_kw`, `battery_charge_today_kwh`,
  `battery_discharge_today_kwh`, `battery_capacity_effective_kwh`, `battery_cycle_count`,
  `battery_derate_reason`, `battery_discharge_floor_percent`, `grid_outage_cause`,
  `grid_outage_minutes_today`, `grid_import_today_kwh`, `grid_export_today_kwh`,
  `export_limit_kw`, `tariff_period`, `grid_import_cost_interval_inr`,
  `grid_export_credit_interval_inr`, `grid_import_cost_today_inr`,
  `grid_export_credit_today_inr`, `net_energy_cost_today_inr`,
  `self_consumption_percent_today`, `self_sufficiency_percent_today`,
  `unserved_energy_today_kwh`, `solar_curtailed_today_kwh`
- `weather.*`: `direct_normal_irradiance_wm2`, `dew_point_c`, `apparent_temperature_c`,
  `wind_gusts_kmh`, `weather_condition`, `sun_azimuth_deg`, `clear_sky_ghi_wm2`,
  `clearness_index`, `day_regime`, `temperature_max_today_c`, `temperature_min_today_c`
- `devices[].*`: `operating_mode`, `runtime_today_minutes`
- `system.*`: `panel_tilt_deg`, `panel_azimuth_deg`

`system_losses_kw` was removed (never read; battery losses sit behind the AC bus).

### `TelemetryRecord` (`extra="allow"`)

| Group | Fields |
|---|---|
| Identity | `timestamp`, `household_id`, `data_source="simulator"`, `data_quality` |
| Solar | `solar_power_kw` + energy today / total / interval |
| Load | `home_load_power_kw` + consumption today / total / interval |
| Battery | `soc` / `soh` / `charge_kw` / `discharge_kw` / `status` |
| Grid | `grid_status` / import / export / totals |
| Balance | flow fields + `energy_balance_status` / `error` / `valid` |
| Nested | `devices[]`, `weather{}`, `location{}`, `system{}`, `load_breakdown_kw{}` |
| AI labels | `scenario`, `active_conditions[]`, `events[]` |
| Diagnostics | PV losses, `inverter_status`, battery temperature / derate / cycles, grid voltage / frequency / outage cause |
| Money + KPIs | tariff period / rate, interval and daily cost, self-consumption %, self-sufficiency % |

Full field list: [simulator/README.md → JSON output](../simulator/README.md#json-output).

> **Interview line.** Charge and discharge are separate non-negative kW fields. Never infer direction from the sign of one `battery_power` value.

---

## 4. CLI + dashboard APIs

### CLI — `python -m simulator.main`

| Flag | Meaning |
|---|---|
| `--weather-mode` | `live` · `fallback` · `historical-style` |
| `--dashboard` | Serve the live UI. Also forces 1 s ticks at speed 1 on the live clock unless `--interval-seconds` / `--speed` are given |
| `--dashboard-host` | Default `127.0.0.1` |
| `--dashboard-port` | Default `8765` |
| `--interval-seconds` | Default `60`; `--dashboard` sets `1` unless given |
| `--speed` | Wall-clock multiplier; `0` = as fast as possible |
| `--start-time` | ISO-8601; if omitted, live clock (`datetime.now`) |
| `--ticks N` | Stop after N readings (`0` = until Ctrl+C / Stop) |
| `--days N` | Backfill N simulated days (sets `--ticks`; speed 0 unless `--speed`). Without `--start-time` it starts N days before today 00:00 |
| `--fresh-state` | Ignore saved state in `data/state/` and start from config values |
| `--scenario` | See [Energy + solar rules](#6-energy--solar-rules) |
| `--location "Pune, India"` | Open-Meteo geocode on start |
| `--country-code IN` | Geocode hint |
| `--no-geocode` | Keep `.env` `LATITUDE` / `LONGITUDE` |
| `--pretty` / `--quiet` | Print JSON or silence stdout |
| `--solar-capacity-kwp` | Nameplate PV |
| `--battery-capacity-kwh` | Nameplate battery |
| `--household-id` | e.g. `home_001`; with the API on, loads only that home's profile |
| `--rabbitmq-url` | AMQP URL, e.g. `amqp://volta:volta@localhost:5672/volta`; publishes ticks and reads device commands |
| `--ingest-url` | Backend base URL or full `/energy/ingest` URL for HTTP publishing (dev only) |
| `--ingest-token` | `X-Ingest-Token` for ingest and profile calls; must match backend `INGEST_TOKEN` (default `dev-ingest-token`) |
| `--from-onboarding` | Load homes from completed onboarding even without publishing; exit if the API cannot be reached |
| `--api-url` | Backend base URL for profiles (default: `--ingest-url`, then `:8000`, then `:8001`) |

### Dashboard HTTP (stdlib, not FastAPI)

| Method | Path | Job |
|---|---|---|
| `GET` | `/` | `suryaa-dashboard.html` |
| `GET` | `/api/latest` | Last `TelemetryRecord` |
| `GET` | `/api/history?limit=120` | Ring buffer |
| `GET` | `/api/stream` | SSE |
| `GET` | `/api/geocode?q=` | City search |
| `GET` | `/api/location` | Current `LocationRecord` |
| `POST` | `/api/location` | Set city object **or** GPS `{lat, lon, source}` |
| `POST` | `/api/stop` | Local-only; close SSE, exit process |

Always open via `http://127.0.0.1:8765` — never `file://`. GPS and SSE need a secure / localhost origin.

---

## 5. Code workflows

### A. One telemetry tick

1. Convert timestamp to household timezone; pick the day's scenario.
2. `WeatherClient.get_weather` (cache lookup or synthetic climate) → scenario overlay → enrichment.
3. `SolarGenerator.compute` → AC potential + loss breakdown (0 at night).
4. `LoadGenerator.generate` = untracked loads + `DeviceEngine.step`.
5. `grid_outage_cause` (off-grid, forced, window, load shedding, random feeder fault); feeder voltage → volt-watt export cap; tariff period.
6. Policy: anti-islanding (no battery → PV off in an outage), goal → discharge floor + grid-charge request, outage load shedding.
7. `dispatch_energy` (priority list below).
8. Actual solar = `solar_to_home + solar_to_battery + solar_to_grid`. Served load = `solar_to_home + battery_to_home + grid_to_home`.
9. Accumulators: solar kWh, load kWh, battery SOC/SOH/temperature, grid import / export / cost.
10. `validate_energy_balance` — warning only, loop continues.
11. Events (diff vs previous tick), `active_conditions`, daily KPIs.
12. Publish JSONL + `live_bus`; dashboard SSE clients see it.

### B. Live clock vs simulated time

`--dashboard` with no `--start-time`: each tick uses `datetime.now(tz)` and sleeps until the next whole second (clocks show `22:04:01`, `22:04:02`, …).

Do **not** pass `--speed 60` for live viewing — that jumps simulated time by one minute per tick.

`--start-time` present: simulated clock advances by `interval_seconds`; `speed` controls wall sleep.

### C. Open-Meteo weather

1. `GET api.open-meteo.com/v1/forecast` — lat, lon, timezone, hourly fields, `daily=sunrise,sunset`
2. Cache hourly rows; interpolate between hour0 and hour1
3. Refresh every `weather_refresh_minutes` **or** if the hour is missing
4. On HTTP failure: reuse cache; if empty, `fallback_weather()`
5. `overlay_scenario()` then applies `cloudy_day` / `rainy_day` / `sensor_failure`

### D. City search (option 1)

- CLI: `--location "Pune, India"` or `GEOCODE_ON_START` + `LOCATION_NAME`
- Dashboard: type city → `GET /api/geocode` → pick result → `POST /api/location`

Open-Meteo Geocoding `/v1/search` (no key). First match → lat, lon, timezone, elevation. `TelemetryGenerator.apply_location` recreates `WeatherClient` and warmups.

Failure: keep Pimpri-Chinchwad / `.env` coords; `data_quality=fallback`.

### E. Browser GPS (option 2)

1. Dashboard on load (and My location) calls `getCurrentPosition`.
2. `POST { latitude, longitude, source: "browser-gps" }`.
3. Server: Open-Meteo forecast `timezone=auto` → timezone + elevation.
4. No reverse city name (Open-Meteo has none) → chip `GPS · lat, lon`.
5. Permission denied → city search still works.

Keep both: GPS = I’m here; search = simulate another home (or VPN / denied permission).

### F. Stop button

1. Frontend closes `EventSource` (no reconnect).
2. `POST /api/stop` (`127.0.0.1` / `::1` only).
3. `live_bus.close()` wakes SSE waiters; HTTP server shutdown.
4. Main loop sees `stop_requested`; SIGINT exits the process.
5. Open-Meteo calls stop even if you cannot find the terminal.

Restart: run `python -m simulator.main --dashboard` again.

---

## 6. Energy + solar rules

### Dispatch priority

1. Solar → home
2. Solar surplus → battery
3. Remaining surplus → grid (zero-export and volt-watt caps)
4. Battery → home (down to the goal's floor)
5. Grid → home
6. Grid → battery (goal-driven, never while discharging)
7. Unserved load if grid down and solar + battery (≤ inverter rating) cannot cover it

### Solar

```
POA       = plane_of_array(GHI, DNI, DHI, sun, tilt≈|lat|, azimuth=equator, albedo)
cell_temp = SAPM(POA, ambient, wind)
dc_kw     = kWp × POA/1000 × 0.92 DC derate × 0.97 shading
            × temp_factor(−0.37 %/°C) × (1 − soiling) × ageing
ac_kw     = inverter(dc_kw)   # part-load efficiency, wake/sleep, clipping
```

- Night = **0**; never exceed `inverter_capacity_kw`
- Measured Open-Meteo GHI already includes clouds / rain — do not derate twice
- Passing-cloud shadows only under broken cloud (20–90 % cover, no fog) give fast ramps; clear and hazy skies stay smooth (haze dims the beam, it does not flicker). Synthetic beam share = 1 − cloud^1.5
- If GHI is missing in daylight (`sensor_failure`) → estimate from clear sky + cloud cover (`irradiance_source="estimated"`)
- Pune calibration: ~1,430 kWh/kWp/year (5.0/day April, 2.5–3.3 monsoon)

### AC-bus check (tolerance 0.05 kW)

```
solar + grid_import + battery_discharge
    ≈ home + grid_export + battery_charge
```

Fail → `energy_balance_status="warning"`, `warnings[]` filled, **keep running**.

### Battery

- SOC persists between ticks (and across restarts via saved state)
- Charge and discharge never in the same interval
- SOC tank = `battery_usable_capacity_kwh` (capped by nameplate) × SOH. Default 9.5 of 10 kWh, same as the backend profile; the reserve is applied once, through `battery_minimum_soc_percent`
- Power limit = min(`battery_max_*_power_kw`, `inverter_capacity_kw`, `battery_c_rate` × nameplate); default C-rate 1.0 (LFP)
- Self-discharge ~2 %/month while idle (never below the floor)
- Derate reason follows the direction: cold blocks charging, so a cold pack that is discharging is not reported as `low_temperature`
- Clamp: min SOC (default 20%) … 100%; CC/CV taper above 90 %
- Thermal model (~90 min time constant); derate near the limit; fault code 2 at 55 °C, clears at 47 °C
- SOH fades with equivalent full cycles
- No battery → SOC 0, status `unavailable`, `battery_present=false`
- Grid import and export are never both &gt; 0 in the same interval

### Default devices

| Device | Behaviour |
|---|---|
| Refrigerator | Compressor duty cycle rises with heat and meal-time door openings; nightly defrost |
| Washing machine | Mid-morning (09:30 window); more likely on weekends; fill / wash / rinse / spin / drain phases |
| Water heater | Need from today's mean temperature (daily high/low); two staggered morning runs in winter, evening run in cold weather; skipped in a heatwave |
| Air conditioner | Thermostat on the **indoor** comfort temperature (see below); afternoon window only when someone is home; hot evenings from 20:00; nights with a 02:30–05:30 sleep timer; never in the cool season (daily mean < 24 °C); part load 25–85 % of rating with outdoor heat |
| Water pump | Short runs with motor-start inrush |
| EV charger (if in catalog) | Evening plug-in, CC then taper, session energy varies by day |

### Indoor temperature (thermal mass)

`engines/building.py`: first-order model, `dT_in/dt = (T_eq − T_in)/τ` with
`T_eq = T_out + 0.8 °C + 2 °C × GHI(kW/m²)` and τ = `BUILDING_THERMAL_TIME_CONSTANT_HOURS`
(default 6 h). A Pune home stays ~29–31 °C on April nights and lags the outdoor
peak by ~3–4 h. Fans, the AC and the fridge read it; telemetry reports it as
`indoor_temperature_c`. Daily high/low come from the weather source
(`weather.temperature_max_today_c` / `temperature_min_today_c`; synthetic
climate or the cached Open-Meteo day).

Typical default home (4 people, one 1.5 kW AC, 2 kW geyser): ~9–10 kWh/day in
winter and the monsoon, 17–20 kWh/day in April–May; the evening (18–22 h) is
the busiest block in every season.

### Inverter

- AC output cap at all times (grid up or down): solar → home/grid + battery → home ≤ `inverter_capacity_kw`; the rest comes from the grid
- Hybrid idle draw `INVERTER_STANDBY_KW` (0.04) while PV is off, reported as `load_breakdown_kw.inverter_standby`
- `meter_type="No export"` behaves like zero-export mode (`config.export_blocked`)

### Scenarios

20 scenarios plus `auto` (season-aware daily mix). See [simulator/README.md → Scenarios](../simulator/README.md#scenarios).

---

## 7. Security / ops

This is a **local generator**, not an API product.

- [ ] No passwords, JWT, or user DB; the only secret is the shared `INGEST_TOKEN` (sent as `X-Ingest-Token`)
- [ ] Dashboard binds `127.0.0.1` by default
- [ ] `POST /api/stop` is local-only (`127.0.0.1` / `::1`)
- [ ] Open-Meteo: no key; ~10k calls/day — cache 30 min, Stop to halt calls
- [ ] Attribution required (CC BY 4.0 / GeoNames)
- [ ] `.env` optional; secrets are not required for weather
- [ ] `extra="allow"` on records so old JSONL stays readable after new keys
- [ ] Never open the HTML as `file://` (GPS + SSE break)

---

## 8. Config

`.env` (copy from `.env.example`) **or** CLI flags. Extra env keys are ignored. No code change to tune a home.

| Group | Keys |
|---|---|
| Home | `HOUSEHOLD_ID`, `TIMEZONE`, `LATITUDE`, `LONGITUDE`, `LOCATION_NAME` |
| Geocode | `GEOCODE_ON_START`, `LOCATION_COUNTRY_CODE` |
| PV | `SOLAR_CAPACITY_KWP`, `INVERTER_CAPACITY_KW`, `SOLAR_EFFICIENCY` (DC derate 0.92), `SHADING_FACTOR`, `PANEL_TILT_DEG`, `PANEL_AZIMUTH_DEG`, `PV_TEMP_COEFFICIENT_PER_C`, soiling + cleaning knobs |
| Household | `HOUSEHOLD_OCCUPANTS`, `WORK_FROM_HOME` |
| Battery | `BATTERY_CAPACITY_KWH`, `INITIAL_BATTERY_SOC_PERCENT`, `BATTERY_MINIMUM_SOC_PERCENT`, `BATTERY_SOH_PERCENT`, `BATTERY_CYCLE_LIFE`, `BATTERY_BACKUP_RESERVE_PERCENT` |
| Grid | `GRID_AVAILABLE`, `ZERO_EXPORT_MODE`, `GRID_OUTAGE_WINDOW`, `LOAD_SHEDDING_WINDOWS`, `RANDOM_GRID_OUTAGES`, `GRID_VOLTAGE_UPPER_LIMIT_V` |
| Goal + tariff | `PRIMARY_GOAL`, `TARIFF_TYPE`, `TARIFF_RATE_INR_PER_KWH`, `EXPORT_CREDIT_INR_PER_KWH`, `METER_TYPE`, ToU windows / multipliers |
| Weather | `WEATHER_MODE`, `WEATHER_REFRESH_MINUTES`, `SCENARIO`, `RANDOM_SEED` |
| Output | `OUTPUT_MAX_MB`, `OUTPUT_BACKUPS`, `PERSIST_STATE`, `STATE_DIR` |
| Backend | `RABBITMQ_URL`, `RABBITMQ_EXCHANGE`, `RABBITMQ_ROUTING_KEY`, `BACKEND_URL`, `INGEST_URL`, `INGEST_TOKEN`, `FROM_ONBOARDING`, `TRACE_PROPAGATION_ENABLED`, `TRACE_SAMPLE_RATIO`, `DEVICE_COMMAND_QUEUE` |
| Devices | `DEVICE_CATALOG_JSON` — override the default appliances |

Onboarding profiles also pass `primary_goal`, tariff, export credit, meter type, system type and panel type (→ temperature coefficient).

Switch live weather off without code change:

```bash
WEATHER_MODE=fallback
# or
python -m simulator.main --weather-mode fallback
```

---

## 9. Testing

```bash
cd repo-root
source simulator/.venv/bin/activate
pytest simulator/tests
```

96 tests. Coverage includes:

- Night solar = 0; cloud and rain derate PV; inverter clip
- SOC never below min / never above 100%; taper near full; no-battery reporting
- Grid import 0 on outage; `off_grid` status; zero-export clips export
- Energy balance within 0.05 kW on every tick of a full simulated day
- Open-Meteo failure → fallback; devices add to home load; seed repeatability
- Sunrise / sunset within 3 min of Open-Meteo; tilted-panel winter gain
- Weather varies day to day and is order-independent; monsoon wetter than winter
- Battery overheating fault; SOH fade; `battery_degraded`
- Anti-islanding; outage load shedding; preserve-backup reserve; ToU grid charging
- Volt-watt curtailment; outage events + labels; neighbour-shared random outages
- `auto` scenario coverage; realistic daily yield / load; state restore; JSONL rotation
- Geocode parse + API failure keeps default coords
- GPS `timezone=auto` parse + forecast failure keeps lat / lon
- `live_bus.close()` drops publish and waiters
- Device commands change the next tick; `traceparent` format and sampling
- Live profile refresh: new home starts, edited home rebuilds with state carried over (same output as an untouched twin), SOC held in the new reserve, battery added/removed, removed home stopped and saved, API down changes nothing, bad profile warned once

No real network required for the suite (httpx calls are monkeypatched).

---

## 10. Trade-offs

<dl>

<dt>Why no FastAPI / Redis / Postgres in the simulator?</dt>
<dd>It is a data generator. Stdlib HTTP + SSE is enough for a local dashboard. It publishes to RabbitMQ and the backend's ingest worker does the storing; the product API stays in <code>backend/</code>.</dd>

<dt>Why not call Open-Meteo every second?</dt>
<dd>Free tier ~10k/day. Weather is hourly; we cache and refresh every 30 min. Live ticks only interpolate the cached hour.</dd>

<dt>Why keep city search <em>and</em> GPS?</dt>
<dd>GPS = current device. Search = another city, CLI, permission denied, VPN. GPS-only would block “I’m in Goa, simulate a Pune home.”</dd>

<dt>Why no reverse-geocoded city name on GPS?</dt>
<dd>Open-Meteo has no reverse endpoint. We take <code>timezone=auto</code> and show coords.</dd>

<dt>Why energy-balance failure does not stop the process?</dt>
<dd>A simulator that dies on a 0.06 kW rounding error is useless for demos. We flag warning and keep streaming.</dd>

<dt>Why <code>charge_kw</code> and <code>discharge_kw</code> instead of signed battery power?</dt>
<dd>Signed power is ambiguous at 0 and easy to misuse in UI / agents. Two non-negative fields match how inverters report.</dd>

<dt>Why <code>--dashboard</code> quiets stdout?</dt>
<dd>One JSON line per second floods the terminal; SSE is the live channel. Use <code>--pretty</code> if you still want JSON printed.</dd>

</dl>

---

## 11. Elevator pitch

> I built a standalone Suryaa solar-home telemetry simulator next to the FastAPI backend. Each tick composes weather, PV, household load, battery, and grid into one JSON record with an energy-balance check that never stops the loop. Live weather comes from Open-Meteo and is cached for 30 minutes; night solar is zero; charge and discharge are separate kW fields. Location can be a geocoded city or browser GPS. A small stdlib HTTP dashboard streams SSE at the real clock so you can watch the home live, search a city, use My location, and Stop the process to halt API calls without finding the terminal.

---

## 12. Cheat sheet

| Topic | File |
|---|---|
| Architecture / CLI / live home refresh | `simulator/main.py` |
| Profile → config | `simulator/profile.py` |
| RabbitMQ / device commands | `simulator/clients/rabbitmq.py`, `simulator/clients/device_commands.py` |
| Config + devices | `simulator/config.py` |
| Records | `simulator/models.py` |
| Compose one tick | `simulator/telemetry_generator.py` |
| Dispatch + balance | `simulator/engines/energy_balance.py` |
| Weather + fallback | `simulator/clients/weather.py` |
| City + GPS location | `simulator/clients/geocoding.py` |
| PV rules | `simulator/engines/solar.py` |
| Appliances | `simulator/engines/device.py` |
| SOC engine | `simulator/engines/battery.py` |
| Import / export | `simulator/engines/grid.py` |
| SSE bus | `simulator/dashboard/live_bus.py` |
| Dashboard + Stop | `simulator/dashboard/server.py` |
| Live UI | `frontend/public/suryaa-dashboard.html` |
| How to run | `simulator/README.md` |
