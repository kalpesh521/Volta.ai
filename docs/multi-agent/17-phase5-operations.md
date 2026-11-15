# 17 — Phase 5: scale and operate (infrastructure items)

Covers tracker items 5.1, 5.2, 5.3 and 5.5. They were written by an infrastructure agent that was stopped part-way on 2026-11-14 and never documented. They were reviewed and tested on 2026-11-15; this document describes what is in the repository and what has and has not been verified. Items 5.4 and 5.6 are not started. See [13](./13-progress-tracker.md).

## 1. What was verified, and what was not

| Item | Verified how | Not verified |
|---|---|---|
| 5.1 Batched ingest worker | 23 core batching tests pass in the full suite (2026-11-15: 2,162 passed, 27 skipped, 0 failed). The 7 opt-in tests (3 on a real RabbitMQ in `test_ingest_rabbitmq.py`, 4 on a real TimescaleDB scratch database in `test_ingest_batch_timescale.py`) were **skipped** in that run and were run separately the same day: **6 of 7 passed on the first run and 7 of 7 passed in each of 31 further runs** (including one on a freshly created database) | **One unexplained failure** on the very first run (the failing test was not captured and it did not recur: see 5.1c). Never run under load, so there is no throughput figure |
| 5.2 Several API workers | 18 + 2 tests (`test_worker_topology.py`, `test_shared_state_across_processes.py`) pass in the full suite with Redis on, including four real worker processes sharing budgets, locks, cool-downs and flags through Redis | `python -m app.serve` was not started with `WEB_CONCURRENCY` above 1 in a container |
| 5.3 Gateway | `docker compose --profile gateway config` is valid | **The Traefik container was never started.** Routing, the rate limit, the body cap, the security headers and TLS are untested |
| 5.5 Simulator `traceparent` | 10 tracing tests; the simulator suite passes (60 tests) | A trace followed end to end through a running stack |

## 2. Batched ingest (5.1)

`app/workers/ingest_batch.py` holds the batching core; `ingest.py` is the thin RabbitMQ shell around it. The core has no broker code and is tested with fake messages.

**Delivery contract: at-least-once, duplicate-safe.**
* A valid tick is buffered and **acknowledged only after the transaction that contains it has committed**.
* A batch is flushed at `INGEST_BATCH_SIZE` ticks or when its oldest tick is `INGEST_BATCH_MAX_AGE_SECONDS` old. At most `RABBITMQ_PREFETCH` ticks are held; further deliveries wait, which in turn stops the broker sending more.
* A message that cannot be parsed or validated is dead-lettered at once.
* The database is unreachable or slow (a transient failure): the whole batch is requeued after a growing pause. Nothing is dropped and no attempt is counted, so an outage never dead-letters data.
* Any other write failure: the batch is retried tick by tick so one bad tick cannot hold back 24 good ones. A failing tick is requeued and dead-lettered after `INGEST_MAX_ATTEMPTS` failures.
* Replicas compete on one queue. The write is an upsert on (household, time), so a duplicate delivery rewrites the same row. Duplicates inside one batch are collapsed.
* **SIGTERM** stops consuming and flushes everything buffered, for up to `INGEST_SHUTDOWN_TIMEOUT_SECONDS`. Whatever cannot be flushed in time is requeued, never silently dropped. Compose gives the container 30 s (`stop_grace_period`), above the 25 s default.
* The Redis live snapshot is published after the ack and is best effort. A hung Redis delays the next flush by at most 5 s and never delays an ack.

Scale with `docker compose up -d --scale ingest-worker=3`. Each replica holds up to 10 database connections: keep replicas × 10 under the TimescaleDB `max_connections`.

Queue lag and batch metrics are exported per worker on port 9100: flush outcome counts, batch size, flush seconds, buffered ticks and queue lag.

| Setting | Default | Meaning |
|---|---|---|
| `INGEST_BATCH_SIZE` | 25 | Ticks per write (clamped to `RABBITMQ_PREFETCH`, with a warning) |
| `INGEST_BATCH_MAX_AGE_SECONDS` | 0.5 | Longest a tick waits for its batch |
| `INGEST_WRITE_TIMEOUT_SECONDS` | 30 | One write |
| `INGEST_MAX_ATTEMPTS` | 5 | Failed writes before a tick is dead-lettered |
| `INGEST_RETRY_BACKOFF_SECONDS` / `_MAX_` | 1 / 30 | Pause after a transient failure, doubling |
| `INGEST_SHUTDOWN_TIMEOUT_SECONDS` | 25 | Flush time after SIGTERM |
| `INGEST_LAG_POLL_SECONDS` | 5 | Queue-lag poll |
| `RABBITMQ_PREFETCH` | 50 | Unacknowledged deliveries per replica |

**Transient errors** are connection and timeout errors, `OperationalError`, `InterfaceError`, an invalidated connection, and SQLSTATE classes 08, 40, 53, 57 and 58. Everything unrecognised is treated as *not* transient, so it is counted and eventually dead-lettered instead of retried forever.

## 3. Several API workers per pod (5.2)

`python -m app.serve` (the Dockerfile `CMD`) runs `WEB_CONCURRENCY` uvicorn worker processes. Each is a separate process with its own memory, exactly like a separate pod, so anything kept in process memory splits: a kill switch flipped through one worker is invisible to the others, budgets multiply by the worker count, a conversation lock does not exclude a request on another worker, and a device action proposed on one worker cannot be confirmed on another.

`app/core/startup_guards.py` checks this once, before any worker starts, and again in the application's lifespan:

| Configuration with more than one worker | Production | Elsewhere |
|---|---|---|
| `AI_PLATFORM_STORE` is not `redis` | **refuses to start** | warning |
| `AI_CHECKPOINT_BACKEND` is not `postgres` | **refuses to start** | warning |
| `RATE_LIMIT_STORAGE_URI` is empty | warning (every per-user limit is N times higher) | warning |

With more than one worker, `/metrics` reports the whole pod: a Prometheus multiprocess directory is prepared before `prometheus_client` is imported (stale files from an earlier run are removed). Graceful shutdown gives in-flight requests `API_GRACEFUL_SHUTDOWN_SECONDS` (default 20) after SIGTERM; compose allows 30 s. Each worker needs roughly 300–400 MB: raise `API_MEMORY_LIMIT` with `WEB_CONCURRENCY`. Default is one worker.

## 4. Gateway (5.3)

An optional Traefik reverse proxy, off unless the profile is selected: `docker compose --profile gateway up -d gateway`. Published on `127.0.0.1` only (HTTP 8088, HTTPS 8443). Configuration is in `deploy/gateway/traefik.yml` (static) and `dynamic.yml` (routes), using the file provider so the Docker socket is never mounted into the proxy. The container is read-only, drops all capabilities and cannot gain privileges.

What it does: routes `/api/*` to the backend with the `/api` prefix stripped; a coarse per-IP rate limit (50 requests per second, burst 100, per gateway instance); a 20 MiB request-body cap (above the 15 MiB upload limit); security headers on every response; JSON access logs that drop `Authorization` and cookies; streaming routes (server-sent events and WebSockets) skip the buffering middleware so they keep working. What it deliberately does not do: the product's own limits (login, assistant, knowledge, token budgets) stay in the backend, which knows who the user is.

**These are development defaults, not a production setup.**
* The HTTPS entrypoint serves Traefik's built-in **self-signed** certificate. For a real certificate, mount the files and use the `tls:` block in `dynamic.yml`, or configure an ACME resolver.
* HTTP is **not redirected** to HTTPS. Turn the commented redirect on in production.
* The API still publishes its own port; close it to make the gateway the only way in.
* Set `FORWARDED_ALLOW_IPS` on the API to the gateway's address (or the compose subnet). Left at `127.0.0.1`, the API sees the gateway's address for every client and its per-IP limits count all clients together. Behind a cloud load balancer, also set the rate limit's `ipStrategy.depth` to the number of trusted proxies.
* The rate limit is in memory: N gateway replicas allow N times the rate.

## 5. Simulator traces (5.5)

The simulator sends a W3C `traceparent` and a matching `x-request-id` with every tick, over HTTP and RabbitMQ (`simulator/tracing.py`, `clients/ingest.py`, `clients/rabbitmq.py`). **On by default** (`trace_propagation_enabled=True`, `trace_sample_ratio=1.0`). The simulator has no tracing SDK and exports no spans: it only mints a trace id and a parent span id, so in the tracing backend the worker's `ingest.process` span appears under that trace id with a parent that was never exported. That is enough to find every hop of one tick by trace id. The sample ratio decides whether the backend records the trace (its sampler follows the parent's flag); lower it for a fast tick rate.

## 6. Known limits

| # | Limit | Needs |
|---|---|---|
| 5.1a | No measured ingest throughput or batch-size tuning; defaults are untested guesses | A load run on real RabbitMQ and TimescaleDB |
| 5.1b | A tick that fails `INGEST_MAX_ATTEMPTS` times is dead-lettered; attempts are counted in memory (bounded) and from the broker's delivery count on quorum queues only | Quorum queues, or accept per-replica counting |
| 5.1c | One of 32 real-infrastructure runs of the 7 opt-in ingest tests failed once, on the first run, and never again in 31 more; the failing test was not captured. Suspect timing (this machine's clock steps back about 0.8 s every 30 s) but that is a guess | Re-run in CI with the failure output kept; if it recurs, give the timing-sensitive test a tolerance |
| 5.2a | `app.serve` not exercised with several workers in a container | A container test |
| 5.3a | Gateway never started; TLS is a placeholder certificate; no HTTP-to-HTTPS redirect; limits per gateway instance | A real run, a real certificate, a shared limiter if replicas are used |
| 5.5a | No end-to-end trace check across simulator, broker and worker | A running stack with tracing on |
