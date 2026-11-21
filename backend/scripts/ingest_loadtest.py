"""
Load test for the batched ingest path (tracker 5.1a): real RabbitMQ, real TimescaleDB, the production batcher and store.

    cd backend
    PYTHONPATH=. ./venv/bin/python scripts/ingest_loadtest.py \\
        --timescale-url postgresql+asyncpg://USER:PASS@127.0.0.1:5433/volta_scratch_loadtest \\
        --rabbitmq-url amqp://volta:volta@127.0.0.1:5672/volta \\
        --ticks 20000 --households 200 --replicas 1 2 --batch-sizes 1 25 100 --json /path/out.json

What it does, per combination of replicas and batch size: publishes `--ticks` telemetry ticks (persistent, with publisher confirms) to
its OWN uniquely named exchange, queue and dead-letter queue, runs that many consumers wired exactly as `app.workers.ingest.run()` wires
one (`declare_topology`, `IngestBatcher`, `BatchingTimescaleStore.upsert_many`), waits until every tick is in the table, and reports

  * throughput: ticks per second from the first publish to the last commit, and the publish rate alone
  * flushes: how many database transactions, ticks per flush, and the time one flush takes (p50 / p95 / max)
  * queue depth: the largest backlog seen while the consumers were catching up
  * correctness: the number of rows stored must equal the number published (duplicates are not expected here), nothing dead-lettered

Safety: the TimescaleDB name must contain "scratch" or "loadtest" (it writes and then deletes `telemetry_ticks` rows of its own
households only), and the queues are deleted afterwards. It never touches the real ingest queue. The numbers describe THIS machine at
that moment: a laptop with a busy Docker host is far slower than a server, so use them to compare settings, not as a capacity promise.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone

import aio_pika
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import settings
from app.workers import ingest as ingest_worker
from app.workers.ingest_batch import BatchSettings, IngestBatcher
from app.workers.timescale_batch import BatchingTimescaleStore

BASE = datetime(2026, 8, 29, 12, 0, tzinfo=timezone.utc)


def sample_tick(household_id: str, minute: int) -> dict:
    """One valid, energy-balanced telemetry tick (the shape the simulator publishes)."""
    interval_h = 1.0 / 60.0
    return {
        "timestamp": (BASE + timedelta(minutes=minute)).isoformat(),
        "household_id": household_id,
        "data_source": "simulator",
        "data_quality": "simulated",
        "solar_power_kw": 3.0,
        "solar_energy_interval_kwh": 3.0 * interval_h,
        "solar_energy_today_kwh": 4.2,
        "solar_energy_total_kwh": 120.0,
        "home_load_power_kw": 1.5,
        "home_consumption_interval_kwh": 1.5 * interval_h,
        "home_consumption_today_kwh": 3.1,
        "home_consumption_total_kwh": 90.0,
        "battery_soc_percent": 62.0,
        "battery_soh_percent": 98.0,
        "battery_charge_power_kw": 1.5,
        "battery_discharge_power_kw": 0.0,
        "battery_energy_available_kwh": 5.0,
        "battery_status": "charging",
        "grid_status": "available",
        "grid_import_power_kw": 0.0,
        "grid_export_power_kw": 0.0,
        "total_import_kwh": 10.0,
        "total_export_kwh": 8.0,
        "solar_to_home_kw": 1.5,
        "solar_to_battery_kw": 1.5,
        "solar_to_grid_kw": 0.0,
        "battery_to_home_kw": 0.0,
        "grid_to_home_kw": 0.0,
        "unserved_load_kw": 0.0,
        "energy_balance_status": "valid",
        "energy_balance_error_kw": 0.0,
        "energy_balance_valid": True,
        "devices": [],
        "weather": {},
    }


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(pct / 100 * (len(ordered) - 1))))]


def check_scratch(url: str) -> None:
    database = make_url(url).database or ""
    if not any(word in database for word in ("scratch", "loadtest")):
        raise SystemExit(f"refusing to run: the database name {database!r} must contain 'scratch' or 'loadtest'")


class Topology:
    """Private exchange and queue names, installed into `settings` for the run and deleted afterwards."""

    def __init__(self) -> None:
        suffix = uuid.uuid4().hex[:8]
        self.names = {
            "RABBITMQ_EXCHANGE": f"loadtest.telemetry.{suffix}",
            "RABBITMQ_QUEUE": f"loadtest.ingest.{suffix}",
            "RABBITMQ_DLX": f"loadtest.dlx.{suffix}",
            "RABBITMQ_DLQ": f"loadtest.ingest.dead.{suffix}",
        }
        self._saved = {key: getattr(settings, key) for key in self.names}

    def install(self) -> None:
        for key, value in self.names.items():
            setattr(settings, key, value)

    def restore(self) -> None:
        for key, value in self._saved.items():
            setattr(settings, key, value)


class Replica:
    def __init__(self, connection, store: BatchingTimescaleStore, batch: BatchSettings, prefetch: int, flush_log: list) -> None:
        self.connection, self.store, self.batch, self.prefetch, self.flush_log = connection, store, batch, prefetch, flush_log
        self.batcher: IngestBatcher | None = None
        self.queue = None
        self.tag: str | None = None

    async def start(self) -> None:
        channel = await self.connection.channel()
        await channel.set_qos(prefetch_count=self.prefetch)
        self.queue = await ingest_worker.declare_topology(channel)

        async def timed_write(records) -> None:
            started = time.perf_counter()
            await self.store.upsert_many(records)
            self.flush_log.append((len(records), time.perf_counter() - started))

        self.batcher = IngestBatcher(write_many=timed_write, tolerance_kw=settings.ENERGY_BALANCE_TOLERANCE_KW, batch=self.batch)
        self.batcher.start()
        self.tag = await self.queue.consume(self.batcher.submit)

    async def stop(self) -> None:
        await self.queue.cancel(self.tag)
        await self.batcher.drain(30)


async def run_one(args, replicas: int, batch_size: int) -> dict:
    topology = Topology()
    topology.install()
    engine = create_async_engine(args.timescale_url, pool_size=max(5, replicas * 2), pool_pre_ping=True)
    prefix = f"lt-{uuid.uuid4().hex[:8]}"
    flush_log: list[tuple[int, float]] = []
    connection = await aio_pika.connect_robust(args.rabbitmq_url)
    result: dict = {"replicas": replicas, "batch_size": batch_size, "prefetch": args.prefetch, "max_age_seconds": args.max_age}
    try:
        # One store per replica, like one process per replica (each has its own connection pool).
        stores = []
        for _ in range(replicas):
            store = BatchingTimescaleStore(engine=create_async_engine(args.timescale_url, pool_size=5, pool_pre_ping=True))
            await store.connect()
            await store.ensure_schema()
            stores.append(store)
        prefetch = max(args.prefetch, batch_size)
        batch = BatchSettings(
            batch_size=batch_size, max_age_seconds=args.max_age, max_buffer=prefetch, max_attempts=5, backoff_base_seconds=0.1
        )
        reps = [Replica(connection, store, batch, prefetch, flush_log) for store in stores]
        # The topology must exist before anything is published: the first replica declares it.
        await reps[0].start()
        for rep in reps[1:]:
            await rep.start()

        channel = await connection.channel(publisher_confirms=True)
        exchange = await channel.get_exchange(topology.names["RABBITMQ_EXCHANGE"])
        households = [f"{prefix}-{i:04d}" for i in range(args.households)]
        per_home = -(-args.ticks // args.households)
        bodies = [
            json.dumps(sample_tick(home, minute)).encode() for minute in range(per_home) for home in households
        ][: args.ticks]

        peak = 0
        stop_poll = asyncio.Event()

        async def poll_depth() -> None:
            nonlocal peak
            probe = await connection.channel()
            while not stop_poll.is_set():
                queue = await probe.declare_queue(topology.names["RABBITMQ_QUEUE"], passive=True)
                peak = max(peak, queue.declaration_result.message_count)
                await asyncio.sleep(0.2)

        poller = asyncio.create_task(poll_depth())
        started = time.perf_counter()
        # Pipelined: waiting for each confirm before sending the next caps the publisher at ~100 messages/s and the test would
        # measure the publisher, not the consumers. A window of in-flight confirms keeps the queue fed.
        for offset in range(0, len(bodies), args.publish_window):
            await asyncio.gather(
                *(
                    exchange.publish(
                        aio_pika.Message(body=body, delivery_mode=aio_pika.DeliveryMode.PERSISTENT),
                        routing_key=settings.RABBITMQ_ROUTING_KEY,
                    )
                    for body in bodies[offset : offset + args.publish_window]
                )
            )
        published = time.perf_counter() - started

        async def stored() -> int:
            async with engine.connect() as conn:
                return int((await conn.execute(text("SELECT count(*) FROM telemetry_ticks WHERE household_id LIKE :p"), {"p": prefix + "-%"})).scalar_one())

        deadline = time.perf_counter() + args.timeout
        count = 0
        while time.perf_counter() < deadline:
            count = await stored()
            if count >= len(bodies):
                break
            await asyncio.sleep(0.1)
        finished = time.perf_counter() - started
        stop_poll.set()
        await poller
        for rep in reps:
            await rep.stop()

        probe = await connection.channel()
        dead = (await probe.declare_queue(topology.names["RABBITMQ_DLQ"], passive=True)).declaration_result.message_count
        sizes = [size for size, _ in flush_log]
        times = [seconds * 1000 for _, seconds in flush_log]
        result.update(
            ticks=len(bodies),
            stored=count,
            complete=count == len(bodies),
            dead_lettered=dead,
            publish_seconds=round(published, 2),
            publish_ticks_per_second=round(len(bodies) / published),
            total_seconds=round(finished, 2),
            ticks_per_second=round(count / finished),
            flushes=len(flush_log),
            ticks_per_flush_mean=round(statistics.fmean(sizes), 1) if sizes else 0,
            flush_ms_p50=round(percentile(times, 50), 1),
            flush_ms_p95=round(percentile(times, 95), 1),
            flush_ms_max=round(max(times), 1) if times else 0,
            peak_queue_depth=peak,
        )
        for store in stores:
            await store.close()
    finally:
        async with engine.begin() as conn:
            await conn.execute(text("DELETE FROM telemetry_ticks WHERE household_id LIKE :p"), {"p": prefix + "-%"})
        await engine.dispose()
        channel = await connection.channel()
        for queue in (topology.names["RABBITMQ_QUEUE"], topology.names["RABBITMQ_DLQ"]):
            await channel.queue_delete(queue)
        for exchange_name in (topology.names["RABBITMQ_EXCHANGE"], topology.names["RABBITMQ_DLX"]):
            await channel.exchange_delete(exchange_name)
        await connection.close()
        topology.restore()
    return result


def render(rows: list[dict]) -> str:
    header = f"{'repl':>4} {'batch':>5} {'ticks':>6} {'ok':>3} {'dead':>4} {'tick/s':>7} {'pub/s':>7} {'flushes':>7} {'t/flush':>7} {'p50ms':>6} {'p95ms':>6} {'maxms':>6} {'peakQ':>6}"
    lines = [header]
    for r in rows:
        lines.append(
            f"{r['replicas']:>4} {r['batch_size']:>5} {r.get('ticks', 0):>6} {'yes' if r.get('complete') else 'NO':>3} {r.get('dead_lettered', 0):>4} "
            f"{r.get('ticks_per_second', 0):>7} {r.get('publish_ticks_per_second', 0):>7} {r.get('flushes', 0):>7} {r.get('ticks_per_flush_mean', 0):>7} "
            f"{r.get('flush_ms_p50', 0):>6} {r.get('flush_ms_p95', 0):>6} {r.get('flush_ms_max', 0):>6} {r.get('peak_queue_depth', 0):>6}"
        )
    return "\n".join(lines)


async def main_async(args) -> int:
    rows = []
    for replicas in args.replicas:
        for batch_size in args.batch_sizes:
            print(f"running replicas={replicas} batch_size={batch_size} ...", file=sys.stderr, flush=True)
            rows.append(await run_one(args, replicas, batch_size))
    print(render(rows))
    if args.json:
        with open(args.json, "w", encoding="utf-8") as handle:
            json.dump({"machine_note": "numbers describe the machine they ran on", "runs": rows}, handle, indent=2)
    incomplete = [r for r in rows if not r.get("complete") or r.get("dead_lettered")]
    return 1 if incomplete else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--timescale-url", required=True, help="a SCRATCH TimescaleDB (the name must contain 'scratch' or 'loadtest')")
    parser.add_argument("--rabbitmq-url", required=True)
    parser.add_argument("--ticks", type=int, default=20000)
    parser.add_argument("--households", type=int, default=200)
    parser.add_argument("--replicas", type=int, nargs="+", default=[1, 2])
    parser.add_argument("--batch-sizes", type=int, nargs="+", default=[1, 25, 100])
    parser.add_argument("--prefetch", type=int, default=100, help="consumer prefetch (raised to the batch size when smaller)")
    parser.add_argument("--max-age", type=float, default=0.5, help="a batch is flushed when its oldest tick is this old (seconds)")
    parser.add_argument("--publish-window", type=int, default=500, help="publishes in flight at once (publisher confirms are awaited together)")
    parser.add_argument("--timeout", type=float, default=300.0, help="give up waiting for the rows after this many seconds")
    parser.add_argument("--json", help="also write the full results here")
    args = parser.parse_args(argv)
    if args.ticks < 1 or args.households < 1 or args.publish_window < 1 or min(args.replicas) < 1 or min(args.batch_sizes) < 1:
        parser.error("ticks, households, replicas and batch sizes must be at least 1")
    check_scratch(args.timescale_url)
    return asyncio.run(main_async(args))


if __name__ == "__main__":
    raise SystemExit(main())
