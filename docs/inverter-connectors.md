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
| `backend/app/connectors/adapters/` | `solaredge.py`, `fronius.py`, `webhook.py`, the `PROVIDERS` catalogue |
| `backend/app/connectors/secrets.py` | AES-256-GCM for stored credentials, bound to the household id |
| `backend/app/connectors/service.py`, `router.py` | Test / save / disconnect, webhook intake |
| `backend/app/workers/connectors.py` | The polling worker (`python -m app.workers.connectors`, compose service `connector-worker`) |
| `backend/alembic/versions/2026121905_home_data_connections.py` | Table `home_data_connections` |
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
| Webhook | Any device or installer script POSTs JSON to the home's secret URL | Use for Growatt, Huawei and anything else until they have their own adapter |
| Growatt, Huawei | Not implemented yet | The catalogue points to the webhook option |

## 6. Settings (`backend/.env`)

| Setting | Default | Notes |
|---|---|---|
| `CONNECTOR_SECRET_KEY` | empty | Required in production (API and worker refuse to boot). Generate: `python -c "from app.connectors.secrets import generate_key; print(generate_key())"`. Empty in development: derived from `JWT_SECRET_KEY` with a warning |
| `CONNECTORS_ENABLED` | true | false: the worker idles, the webhook answers 404 |
| `CONNECTOR_POLL_TICK_SECONDS` | 5 | How often the worker looks for due connections |
| `CONNECTOR_MAX_CONCURRENCY` | 8 | Vendor calls in flight per worker |
| `CONNECTOR_STALE_AFTER_SECONDS` | 1800 | Connector readings are fresh for twice this |
| `CONNECTOR_ALLOW_PRIVATE_HOSTS` | false | Allow Fronius on private LAN addresses (self-hosted only) |

## 7. Known limits

- Growatt and Huawei have no adapter yet (webhook only).
- The home's timezone is always Asia/Kolkata: onboarding stores a free-text location.
- SolarEdge's power-flow response has no timestamp, so samples carry the fetch time.
- The SolarEdge overview call is throttled per worker process, so N replicas can make up to N overview calls per 30 min.
- The Fronius address check resolves the name once; the HTTP client resolves it again (DNS rebinding is not prevented).
- The webhook rate limit is per IP, not per token.
- No Prometheus counters for connector polls yet.
- Screens mark values that are missing, not values that were derived (`field_quality` is available to them).
- Real devices (smart plugs, EV chargers) are not controlled for connector homes: device actions stay in the
  existing virtual mode until a device integration exists.
