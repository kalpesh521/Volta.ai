# Real inverter connectors

How a real customer's solar system feeds Volta instead of the simulator.

**Sister docs:** [Telemetry ingest](./telemetry_ingest.md) · [Simulator](./simulator.md) · [Docs hub](./README.md)

---

## 1. The idea in one picture

```
Vendor (SolarEdge cloud API · Fronius local API · any device pushing JSON)
   │
   ├─ connector-worker  polls each connected home on the vendor's own schedule
   │    └─ Adapter (one per vendor)    vendor JSON → PartialReading (our names, kW/kWh/%, None = not reported)
   ├─ POST /energy/connectors/webhook/{token}   devices that push instead of being polled
   │
   └─ Normalizer   PartialReading → TelemetryRecord payload
        ├─ derives what physics allows (load, grid or battery power from the AC balance; energy from counters or power × time)
        ├─ leaves what it cannot know as null (battery level / health), never 0
        ├─ tags every field: field_quality = measured | derived | missing
        └─ keeps unknown vendor fields under vendor_extra
   │
   ▼  same RabbitMQ exchange + routing key the simulator uses
ingest-worker → Timescale + Redis → WebSocket → dashboard, alerts, automations, Suryaa  (no vendor knowledge)
```

A home with no connection keeps running on the simulator ("Demo data"). A home with a connection, in any status, is
taken off the simulator so demo numbers never mix into real history. Disconnecting returns it to demo data.

**Why not GraphQL?** GraphQL would only change how our own frontend asks our backend for data, which REST + WebSocket
already does well. The hard part is vendor → us, and vendor APIs (REST, Modbus, MQTT) are not ours to change. The
adapter + normalizer layer solves that.

## 2. Code map

| Path | What |
|---|---|
| `backend/app/connectors/contracts.py` | `PartialReading`, `Capabilities`, `HomeFacts`, `AdapterError`, `InverterAdapter`, `split_signed` |
| `backend/app/connectors/normalizer.py` | `normalize(reading, facts, state)`: pure, no I/O. `CounterState` is stored on the connection between polls |
| `backend/app/connectors/flows.py` | Splits measured power into flows (solar → home, …) in the simulator's priority order |
| `backend/app/connectors/adapters/` | `solaredge.py`, `fronius.py`, `growatt.py`, `huawei.py` (built, hidden until its sign conventions are confirmed on a real plant), `webhook.py`, shared HTTP helpers `_http.py` / `_vendor_http.py`, the `PROVIDERS` catalogue (credential fields can be optional: `required`) |
| `backend/app/connectors/timezones.py` | Resolves the home's IANA timezone from its location when a connection is saved |
| `backend/app/connectors/secrets.py` | AES-256-GCM for stored credentials, bound to the household id |
| `backend/app/connectors/service.py`, `router.py` | Test / save / disconnect, webhook intake |
| `backend/app/workers/connectors.py` | The polling worker (`python -m app.workers.connectors`, compose service `connector-worker`) |
| `backend/alembic/versions/2026121905_home_data_connections.py` | Table `home_data_connections` |
| `backend/alembic/versions/2026122601_connection_timezone.py` | `home_data_connections.timezone` |
| `frontend/src/pages/app/settings/ConnectionSettings.tsx` | Settings → Solar system connection |

## 3. Missing and new fields

| Situation | What happens |
|---|---|
| Solar power missing | Sample skipped (`insufficient_fields:solar`) |
| One of load / grid / battery power missing | Derived from `solar + import + discharge = load + export + charge`, tagged `derived` |
| Two or more of them missing | Sample skipped: one equation cannot give two unknowns |
| Signed power (e.g. Fronius `P_Grid`) | Split into import/export, charge/discharge |
| Only one direction reported and it is active | The other side is 0 (they cannot both be positive) |
| Home has no battery | Battery power 0, status `unavailable` (same as the simulator) |
| Battery level / health not reported | `null` end to end; the UI shows "—  Not reported by your inverter"; low-battery alerts and SOC rules do not fire |
| Lifetime counters reported | Interval energy = counter difference; a counter that goes backwards (reset) falls back to power × time |
| No counters | Interval energy = power × elapsed time; today/total are running sums reset at local midnight |
| Gap longer than an hour | No energy credited for the gap |
| Vendor field we do not model | Kept under `vendor_extra` (stored in the payload, never shadows a canonical name) |

Freshness: a polled connector reports every 5–15 min, so for any `data_source` other than `simulator` a reading stays
fresh for `2 × CONNECTOR_STALE_AFTER_SECONDS` (default 1 h). This applies to the dashboard "stale" flag, Suryaa,
alerts (including inverter offline and the daily underperformance check) and automation rules.

## 4. API

All JWT routes take the optional `household_id` query like the rest of `/energy/me/*`.

| Method + path | Does |
|---|---|
| `GET /energy/connectors/providers` | Catalogue: provider, label, credential fields, poll interval, available, note |
| `GET /energy/me/connection` | Status: `not_connected` (Demo data) · `active` · `error` · `auth_failed` · `paused`, capabilities, last update, last error |
| `POST /energy/me/connection/test` | One live fetch, nothing saved: `{ok, capabilities, sample, error}`. 10/min |
| `PUT /energy/me/connection` | Tests, then saves encrypted credentials. Webhook: returns `webhook_url` once. 10/min |
| `DELETE /energy/me/connection` | Back to the simulator |
| `POST /energy/connectors/webhook/{token}` | No JWT. One reading or a list of up to 100 in `PartialReading` shape → 202 `{accepted, skipped}` |

Credentials are never returned, logged or put in an error message.

## 5. Providers

| Provider | How | Limits |
|---|---|---|
| SolarEdge | Monitoring API with the site's API key and site id | 300 calls/day/site: polled every 10 min, lifetime overview at most every 30 min |
| Fronius | Local Solar API v1 on the inverter's address | The backend must reach the inverter. Hosted: through a public relay or port forward. Private (LAN) addresses are refused unless `CONNECTOR_ALLOW_PRIVATE_HOSTS=true` (self-hosted on the customer's LAN only). Loopback and cloud metadata addresses are always refused |
| Growatt | OpenAPI v1 (cloud) with the account's API token; optional server (official regional hosts only: `openapi.growatt.com`, `openapi-cn`, `openapi-us`, `openapi-au`), plant ID and inverter serial | One call per endpoint every 5 min (code 10012; a breach can lock the account for a day): polled every 360 s. Plant and device lists cached 6 h per process, so a steady poll is one call. MIN/TLX (type 7) and SPH/MIX (type 5) read in full; other device types fall back to the plant overview (solar only) |
| Huawei FusionSolar (**hidden: coming soon**) | Northbound API (cloud) with an API account (user name + system code) created under System > Company Management > Northbound Management; region host must be `*.fusionsolar.huawei.com` (HTTPS); optional plant code | One real-time call per device type every 5 min (failCode 407): polled every 360 s, at most 3 calls (inverter, battery, power sensor). Plant and device lists (about 25 calls a day) cached 12 h. Session token cached per process; failCode 305 → exactly one re-login and retry |
| Webhook | Any device or installer script POSTs JSON to the home's secret URL | Use for any brand without its own adapter |

Field mapping and doc sources are in the module docstrings of `adapters/growatt.py` and `adapters/huawei.py`. Both
reuse the reading they fetched less than 290 s ago, so "Test connection" followed by "Save" makes one vendor fetch, not
two.

## 6. Settings (`backend/.env`)

| Setting | Default | Notes |
|---|---|---|
| `CONNECTOR_SECRET_KEY` | empty | Required in production (API and worker refuse to boot). Generate: `python -c "from app.connectors.secrets import generate_key; print(generate_key())"`. Empty in development: derived from `JWT_SECRET_KEY` with a warning |
| `CONNECTORS_ENABLED` | true | false: the worker idles, the webhook answers 404 |
| `CONNECTOR_POLL_TICK_SECONDS` | 5 | How often the worker looks for due connections |
| `CONNECTOR_MAX_CONCURRENCY` | 8 | Vendor calls in flight per worker |
| `CONNECTOR_STALE_AFTER_SECONDS` | 1800 | Connector readings are fresh for twice this |
| `CONNECTOR_ALLOW_PRIVATE_HOSTS` | false | Allow Fronius on private LAN addresses (self-hosted only) |
| `CONNECTOR_WEBHOOK_RATE_LIMIT` | 60/minute | Pushes per webhook token, keyed by a short hash of the token (never the token). The per-IP `RATE_LIMIT_INGEST` (120/minute) applies as well, so one installer pushing for several homes from one IP gets a bucket per home |
| `CONNECTOR_GEOCODING_URL` | Open-Meteo geocoding search | Saving a connection (PUT) looks up the home's IANA timezone from its onboarding location and stores it on the connection (`home_data_connections.timezone`). The worker and the webhook use it for "today" sums that reset at local midnight. Empty: no lookup |
| `CONNECTOR_GEOCODING_TIMEOUT_SECONDS` | 3 | Total time the lookup may take. A timeout, an error, no match or an unknown zone never blocks the save: the default zone is used |
| `CONNECTOR_DEFAULT_TIMEZONE` | Asia/Kolkata | Zone for homes with an empty location, a failed lookup, or a connection saved before the lookup existed (reconnect to pick up the real zone) |
| `CONNECTOR_GAUGE_REFRESH_SECONDS` | 60 | How often the worker refreshes `volta_connector_connections` (one GROUP BY query) |

Prometheus metrics (worker on `WORKER_METRICS_PORT`, webhook on the API's `/metrics`). Labels are the provider and fixed
words only, never a household id or a credential:

| Metric | Labels | Meaning |
|---|---|---|
| `volta_connector_polls_total` | provider, outcome (`ok` · `skipped` · `retryable_error` · `error` · `auth_failed` · `decrypt_failed`) | Worker polls. `skipped`: the connection changed while it was polled, outcome dropped |
| `volta_connector_poll_seconds` | provider | Histogram: one poll (fetch, normalize, publish, record) |
| `volta_connector_readings_published_total` | provider | Readings put on the telemetry route (polled and webhook) |
| `volta_connector_samples_skipped_total` | provider, reason (`insufficient_fields` · `stale_or_duplicate` · `invalid_record` · `other`) | Vendor samples not turned into a reading (reason prefix only) |
| `volta_connector_webhook_requests_total` | outcome (`accepted` · `unknown_token` · `invalid_body` · `too_large` · `unavailable` · `error`) | Webhook pushes. Rate-limited requests (429) are refused before this is counted |
| `volta_connector_connections` | provider, status | Gauge: connections by status, refreshed by the worker |

## 7. Known limits

- Growatt and Huawei have been tested only against recorded-shape fixtures, never against a real account.
- Huawei: the sign of the power sensor's `active_power` (import vs export) and of the battery's `ch_discharge_power`
  (charge vs discharge) are not stated in the documentation we could read. Until a real system confirms them
  (`METER_POSITIVE_MEANS` / `BATTERY_POSITIVE_MEANS` in `adapters/huawei.py`), grid and battery power stay unknown and
  the raw signed values are kept in `vendor_extra`. With load also unreported, the normalizer has two or more unknowns
  and skips those samples. Solar, lifetime yield and battery level are still read.
- Huawei: grid meters of type 17 (their `active_power` unit changed from kW to W between API versions), EMMA and
  C&I ESS devices are not read. Several meters or batteries: power is summed or skipped, never guessed.
- Huawei: one session per API account. Several homes on one installer account share one token, but each home polls
  separately, so they can hit the per-account limit of one real-time call per device type every 5 minutes (407).
  Calls are not batched across homes yet.
- Growatt: the MIN/TLX and SPH/MIX field names (`ppv`, `pacToUserTotal`, `pacToGridTotal`, `pacToLocalLoad`,
  `bdc1ChargePower`, `bmsSoc`, `pcharge1`, `pdischarge1`, `bmsSOC`, …) come from the `growattServer` client library and
  the Home Assistant integration, because Growatt's current ShowDoc pages cannot be read without a browser session.
  Which error code a wrong token returns is not documented (10011 and 10008 are treated as auth failures). The vendor
  `time` field has no zone, so samples carry the fetch time.
- Growatt and Huawei discovery caches, session tokens and rate-limit spacing are per worker process.
- The timezone is looked up when the connection is saved: if the user later changes the home's location in
  onboarding, the stored zone stays until they save the connection again.
- SolarEdge's power-flow response has no timestamp, so samples carry the fetch time.
- The SolarEdge overview call is throttled per worker process, so N replicas can make up to N overview calls per 30 min.
- The Fronius address check resolves the name once; the HTTP client resolves it again (DNS rebinding is not prevented).
- Screens mark values that are missing, not values that were derived (`field_quality` is available to them).
- Real devices (smart plugs, EV chargers) are not controlled for connector homes: device actions stay in the
  existing virtual mode until a device integration exists.
