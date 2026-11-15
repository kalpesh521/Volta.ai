"""
Measure LangGraph checkpoint write volume per question and per conversation (tracker 4.6). No real model is called.

    cd backend
    PYTHONPATH=. ./venv/bin/python scripts/measure_checkpoint_volume.py                     # in-memory saver (counts, bytes)
    PYTHONPATH=. ./venv/bin/python scripts/measure_checkpoint_volume.py --backend postgres \\
        --database-url postgresql+asyncpg://... --json /path/out.json                        # real saver and real table sizes

The Postgres mode needs a scratch database that has the `langgraph` schema permissions (the script creates the tables
itself) and writes only under thread ids that start with `measure-`; it deletes them when it finishes. Never point it at a
database you care about; use a throwaway one.

For every durability mode (`sync`, `async`, `exit`) it reports, over the same workload:
  * per question, each asked as the first turn of a fresh thread: checkpoints, pending-write batches, writes, bytes
  * per conversation of 1, 5 and 10 turns: the same totals, so growth per turn is visible
  * Postgres mode only: bytes actually stored (checkpoints, blobs, writes tables, with indexes) per conversation, and
    the wall-clock time of a turn, which is where `sync` and `async` differ.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
import time
from typing import Any

from app.agents_platform.evals.measure_checkpoint_volume import (
    DURABILITY_MODES,
    QUESTIONS,
    as_dict,
    build_runtime,
    conversation_of,
    run_questions,
    summarize,
)
from app.ai.checkpoint_metering import MeteredInMemorySaver, VolumeMeter
from app.ai.checkpointer import CheckpointerProvider, libpq_conninfo
from app.ai.config import AISettings

TURN_COUNTS = (1, 5, 10)


async def _sizes(conninfo: str, schema: str, thread_prefix: str) -> dict[str, int]:
    """Bytes actually stored for the measurement threads, from the database itself."""
    import psycopg

    async with await psycopg.AsyncConnection.connect(conninfo, autocommit=True) as conn:
        out: dict[str, int] = {}
        for table, expr in (
            ("checkpoints", "coalesce(sum(pg_column_size(checkpoint) + pg_column_size(metadata)), 0)"),
            ("checkpoint_blobs", "coalesce(sum(octet_length(blob)), 0)"),
            ("checkpoint_writes", "coalesce(sum(octet_length(blob)), 0)"),
        ):
            row = await (await conn.execute(f"SELECT {expr}, count(*) FROM {schema}.{table} WHERE thread_id LIKE %s", (thread_prefix + "%",))).fetchone()
            out[f"{table}_bytes"], out[f"{table}_rows"] = int(row[0]), int(row[1])
        out["rows_total"] = out["checkpoints_rows"] + out["checkpoint_blobs_rows"] + out["checkpoint_writes_rows"]
        out["stored_bytes"] = out["checkpoints_bytes"] + out["checkpoint_blobs_bytes"] + out["checkpoint_writes_bytes"]
        return out


async def _cleanup(saver: Any, thread_ids: list[str]) -> None:
    for thread_id in thread_ids:
        await saver.adelete_thread(thread_id)


async def measure(backend: str, database_url: str | None, schema: str) -> dict[str, Any]:
    runtime = await build_runtime()
    provider: CheckpointerProvider | None = None
    conninfo = ""
    if backend == "postgres":
        provider = CheckpointerProvider()
        ai = AISettings(_env_file=None, AI_CHECKPOINT_BACKEND="postgres", AI_CHECKPOINT_DATABASE_URL=database_url or "", AI_CHECKPOINT_SCHEMA=schema)
        await provider.start(ai, auto_setup=True)
        conninfo = libpq_conninfo(database_url or "")

    report: dict[str, Any] = {"backend": backend, "workload": {"questions": list(QUESTIONS)}, "durability": {}}
    threads: list[str] = []
    try:
        for mode in DURABILITY_MODES:
            def fresh_saver():
                if provider is not None:
                    provider.saver.meter = VolumeMeter()  # type: ignore[attr-defined]
                    return provider.saver
                return MeteredInMemorySaver(meter=VolumeMeter())

            per_question = []
            for index, question in enumerate(QUESTIONS[:-1]):  # the follow-up only means something inside a conversation
                thread = f"measure-{mode}-q{index}-{time.time_ns()}"
                threads.append(thread)
                started = time.perf_counter()
                rows, _ = await run_questions([question], saver=fresh_saver(), thread=thread, durability=mode, runtime=runtime)
                per_question.append({**as_dict(rows)[0], "seconds": round(time.perf_counter() - started, 4)})

            conversations = {}
            for turns in TURN_COUNTS:
                thread_id = f"measure-{mode}-c{turns}-{time.time_ns()}"
                threads.append(thread_id)
                saver = fresh_saver()
                started = time.perf_counter()
                rows, _ = await run_questions(conversation_of(turns), saver=saver, thread=thread_id, durability=mode, runtime=runtime)
                elapsed = time.perf_counter() - started
                entry: dict[str, Any] = {"turns": turns, "per_turn": as_dict(rows), "summary": summarize(rows), "seconds": round(elapsed, 4)}
                if provider is not None:
                    entry["stored"] = await _sizes(conninfo, schema, thread_id)
                conversations[str(turns)] = entry
            report["durability"][mode] = {
                "per_question": per_question,
                "per_question_summary": {
                    **summarize_dicts(per_question),
                    "median_seconds": round(statistics.median(q["seconds"] for q in per_question), 4),
                },
                "conversations": conversations,
            }
        if provider is not None:
            # Table sizes with indexes for the whole measurement, taken before cleanup.
            import psycopg

            async with await psycopg.AsyncConnection.connect(conninfo, autocommit=True) as conn:
                totals = {}
                for table in ("checkpoints", "checkpoint_blobs", "checkpoint_writes"):
                    row = await (await conn.execute(f"SELECT pg_total_relation_size('{schema}.{table}'), (SELECT count(*) FROM {schema}.{table})")).fetchone()
                    totals[table] = {"total_relation_bytes": int(row[0]), "rows": int(row[1])}
                report["table_sizes_before_cleanup"] = totals
            report["payload_before_cleanup"] = await _sizes(conninfo, schema, "measure-")
            relation_bytes = sum(t["total_relation_bytes"] for t in totals.values())
            report["relation_bytes_per_payload_byte"] = round(relation_bytes / max(report["payload_before_cleanup"]["stored_bytes"], 1), 2)
    finally:
        if provider is not None:
            await _cleanup(provider.saver, threads)
            await provider.stop()
    return report


def summarize_dicts(rows: list[dict[str, Any]]) -> dict[str, float]:
    n = max(len(rows), 1)
    return {
        "mean_puts": round(sum(r["puts"] for r in rows) / n, 2),
        "mean_put_writes": round(sum(r["put_writes"] for r in rows) / n, 2),
        "mean_pending_writes": round(sum(r["pending_writes"] for r in rows) / n, 2),
        "mean_total_bytes": round(sum(r["total_bytes"] for r in rows) / n),
        "max_total_bytes": max((r["total_bytes"] for r in rows), default=0),
    }


def print_report(report: dict[str, Any]) -> None:
    print(f"backend: {report['backend']}\n")
    for mode, data in report["durability"].items():
        s = data["per_question_summary"]
        print(f"[durability={mode}] per question (fresh thread): puts {s['mean_puts']}, put_writes {s['mean_put_writes']}, "
              f"pending writes {s['mean_pending_writes']}, bytes mean {s['mean_total_bytes']:,} max {s['max_total_bytes']:,}, "
              f"median {s['median_seconds']}s")
        for turns, conv in data["conversations"].items():
            c = conv["summary"]
            stored = conv.get("stored")
            extra = f", stored in Postgres {stored['stored_bytes']:,} B in {stored['rows_total']} rows" if stored else ""
            print(f"    {turns:>2} turn(s): {c['total_bytes']:,.0f} B serialized, mean puts/turn {c['mean_puts']:.1f}, "
                  f"mean writes/turn {c['mean_pending_writes']:.1f}, {conv['seconds']}s{extra}")
    if "table_sizes_before_cleanup" in report:
        print("\ntable sizes (with indexes):", json.dumps(report["table_sizes_before_cleanup"]))
        print("payload of all measurement threads:", json.dumps(report["payload_before_cleanup"]), "| table+index bytes per payload byte:", report["relation_bytes_per_payload_byte"])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--backend", choices=("memory", "postgres"), default="memory")
    parser.add_argument("--database-url", default=None, help="SQLAlchemy URL of a SCRATCH Postgres (postgres mode)")
    parser.add_argument("--schema", default="langgraph")
    parser.add_argument("--json", default=None, help="write the full report here")
    args = parser.parse_args(argv)
    if args.backend == "postgres" and not args.database_url:
        parser.error("--database-url is required for --backend postgres")
    report = asyncio.run(measure(args.backend, args.database_url, args.schema))
    print_report(report)
    if args.json:
        with open(args.json, "w", encoding="utf-8") as handle:
            json.dump(report, handle, indent=2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
