# 17 — Phase 5: scale and operate (infrastructure items)

Covers tracker items 5.1, 5.2, 5.3 and 5.5 (updated 2026-11-21: gateway started and tested, ingest flake explained, load test added). They were written by an infrastructure agent that was stopped part-way on 2026-11-14 and never documented. They were reviewed and tested on 2026-11-15; this document describes what is in the repository and what has and has not been verified. Items 5.4 and 5.6 were built by other stopped agents and are documented in [18 §13](./18-phase3-4-build-notes.md) (reviewed 2026-11-21). See [13](./13-progress-tracker.md).

## 1. What was verified, and what was not

| Item | Verified how | Not verified |
|---|---|---|
| 5.1 Batched ingest worker | 23 core batching tests pass in the full suite (2026-11-15: 2,162 passed, 27 skipped, 0 failed). The 7 opt-in tests (3 on a real RabbitMQ in `test_ingest_rabbitmq.py`, 4 on a real TimescaleDB scratch database in `test_ingest_batch_timescale.py`) were **skipped** in that run and were run separately the same day: **6 of 7 passed on the first run and 7 of 7 passed in each of 31 further runs** (including one on a freshly created database) | **One unexplained failure** on the very first run (the failing test was not captured and it did not recur: see 5.1c). Never run under load, so there is no throughput figure | **Update 2026-11-21: 5.1c is explained and fixed** (section 2.1): the one failure was the test cleanup deleting a concurrent run's rows, reproduced 13 times in 20 and now 0 in 20; and a **load test** now exists (`scripts/ingest_loadtest.py`, section 2.2).
| 5.2 Several API workers | 18 + 2 tests (`test_worker_topology.py`, `test_shared_state_across_processes.py`) pass in the full suite with Redis on, including four real worker processes sharing budgets, locks, cool-downs and flags through Redis | `python -m app.serve` was not started with `WEB_CONCURRENCY` above 1 in a container |
| 5.3 Gateway | `docker compose --profile gateway config` is valid. **Started and tested for real on 2026-11-21** (section 4): 16 opt-in tests (`tests/test_gateway_live.py`) run the shipped `deploy/gateway` files in a throwaway Traefik container in front of a synthetic upstream; 9 deliberate breakages of the config were each caught | A real certificate, the HTTP-to-HTTPS redirect, and the client address behind Docker's port NAT (see 5.3b) |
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

### 2.1 The one unexplained failure (5.1c) is explained

The opt-in Timescale test cleaned up with `DELETE ... WHERE household_id LIKE 'p5-%'`, which also deleted the rows of any other run using the same database at the same moment, so that run saw "0 rows where 40 were written". It happened once because two runs overlapped (background agents were running them). On 2026-11-21 the old cleanup was restored in a private copy and run as four concurrent runs, five times over, against a real TimescaleDB: **13 of 20 runs failed** with `assert 5 == 40` (the signature of the original failure). The shipped test deletes only its own household, and the same load gave **0 failures in 20** (each run also covered the 3 real-RabbitMQ tests). A regression test for the isolation exists (`test_one_runs_cleanup_never_deletes_the_rows_of_a_run_in_progress`).

### 2.2 Load test (5.1a)

`scripts/ingest_loadtest.py` publishes ticks to its own private exchange and queues on the real RabbitMQ and runs the production batcher and store against a **scratch** TimescaleDB (it refuses any database whose name lacks "scratch" or "loadtest"), then deletes everything it made. Measured 2026-11-21 on a busy WSL2 laptop (10,000 ticks across 200 homes, prefetch 100, batches flushed at the size or after 0.5 s; nothing was dead-lettered and every tick was stored in every run):

| Replicas | Batch size | Ticks/s | Flush p50 / p95 | Ticks per flush |
|---|---|---|---|---|
| 1 | 1 | 74 | 11 / 24 ms | 1 |
| 1 | 25 (the default) | 450 | 44 / 73 ms | 25 |
| 1 | 100 | 480 | 124 / 166 ms | 100 |
| 2 | 1 | 109 | 16 / 31 ms | 1 |
| 2 | 25 | 588 | 62 / 127 ms | 25 |
| 2 | 100 | 659 | 134 / 259 ms | 99 |

What it says: batching is the whole story (a batch of 25 is **6 times** faster than one transaction per tick); going from 25 to 100 adds little, so the default of 25 is a sound choice; a second replica adds about 30 % here, because the single database connection pool and this laptop's CPU are the limit, not the consumer. At 450 ticks/s one replica serves about 27,000 homes sending a tick a minute, or about 2,250 sending one every 5 seconds (arithmetic from the measurement, not a capacity promise: a server will differ, and the API, Redis publish and queries compete for the same database). It measures the write path only.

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

**Verified for real on 2026-11-21** with `tests/test_gateway_live.py` (opt-in: `TEST_GATEWAY=1`, needs Docker). It starts its own throwaway Traefik container from the shipped `traefik.yml` and `dynamic.yml` (only the backend address is replaced) in front of a synthetic upstream, never touching your stack, and removes the container afterwards. 16 tests, all passing, covering: the `/api` prefix strip and that other paths are not routed; the security headers and that no `Server` or `X-Powered-By` header is sent; HSTS on HTTPS only; the self-signed placeholder certificate (and that a verifying client rejects it); server-sent events arriving **as produced** (the first event after 0.1 s of a 5 s stream: not buffered); a WebSocket upgrade through `/api/ws/*`; a slow 3 s response not cut; the request cap (20 MiB passes whole, 21 MiB is a 413 from the gateway); the per-IP limit (600 simultaneous requests: some 429, then service returns after a pause); an upstream that dies (502 at once, 503 "no available server" after the health check, recovery when it returns); the access log keeping `User-Agent` and never an `Authorization` header or cookie. Nine deliberate breakages of the real config files (burst limit, body cap, nosniff, HSTS, prefix strip, the streaming router, the health check, log headers, the HTTP redirect) were each caught.

**Open (5.3c): an SSE stream through Traefik is sometimes cut after its first event.** On this WSL2/Docker host about 1 request in 4 to the streaming route ends after the first event with `incomplete chunked read` (the access log shows `OriginStatus: 0` and a 2 ms duration for those requests). The same uvicorn upstream, called directly over one pooled keep-alive connection, delivered 12 of 12 streams whole; turning off Traefik's upstream keep-alive (`maxIdleConnsPerHost: -1`) did not help (6 of 12 cut), so connection reuse is ruled out. Not yet known whether it is Docker's NAT to `host-gateway`, the in-process test upstream, or Traefik itself; it has to be repeated against a real API container on the compose network before the gateway carries streamed answers. The two streaming tests are marked as a known-open `xfail` (not strict) until then.

Found while doing it: (a) behind Docker's published ports the gateway sees the Docker bridge address (`172.17.0.1`), not the client's, so the per-IP rate limit counts every client together in that setup (5.3b); (b) a request no router matches gets Traefik's own plain `404 page not found`, without the security headers or the API's JSON error shape; (c) your running API container is from 2026-11-09 and has no `/v2/assistant` routes, so a real streaming request through the compose gateway returns 404 until it is rebuilt.

## 5. Simulator traces (5.5)

The simulator sends a W3C `traceparent` and a matching `x-request-id` with every tick, over HTTP and RabbitMQ (`simulator/tracing.py`, `clients/ingest.py`, `clients/rabbitmq.py`). **On by default** (`trace_propagation_enabled=True`, `trace_sample_ratio=1.0`). The simulator has no tracing SDK and exports no spans: it only mints a trace id and a parent span id, so in the tracing backend the worker's `ingest.process` span appears under that trace id with a parent that was never exported. That is enough to find every hop of one tick by trace id. The sample ratio decides whether the backend records the trace (its sampler follows the parent's flag); lower it for a fast tick rate.

## 6. Known limits

| # | Limit | Needs |
|---|---|---|
| 5.1a | *Measured on 2026-11-21 (section 2.2):* about 450 ticks/s per replica at the default batch size on a busy laptop, 6 times the throughput of one transaction per tick. Not measured: a server, the read path, or the Redis publish under load | A run on the target hardware |
| 5.1b | A tick that fails `INGEST_MAX_ATTEMPTS` times is dead-lettered; attempts are counted in memory (bounded) and from the broker's delivery count on quorum queues only | Quorum queues, or accept per-replica counting |
| 5.1c | *Closed 2026-11-21 (section 2.1):* the failure was the test cleanup deleting a concurrent run's rows; reproduced 13 in 20, fixed 0 in 20 | none |
| 5.2a | `app.serve` not exercised with several workers in a container | A container test |
| 5.3a | *Started and tested 2026-11-21 (section 4).* Still open: TLS is a placeholder certificate; no HTTP-to-HTTPS redirect; limits per gateway instance | A real certificate and the redirect for production; a shared limiter if replicas are used |
| 5.3b | Behind Docker's published ports the gateway sees the bridge address as the client, so its per-IP limit (and the API's, through `FORWARDED_ALLOW_IPS`) counts all clients together | Run it where it sees real client addresses (host network, or behind a load balancer with `ipStrategy.depth`) |
| 5.3c | An SSE stream through the gateway is cut after the first event in about 1 request in 4 on this host (above); keep-alive reuse ruled out, cause unknown | Repeat against a real API container on the compose network; then fix or document |
| 5.5a | No end-to-end trace check across simulator, broker and worker | A running stack with tracing on |
