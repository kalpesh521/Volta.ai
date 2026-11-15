"""Checkpoint volume metering (tracker 4.6): the counters count what the saver stores, and change nothing about it."""
from __future__ import annotations

from langgraph.checkpoint.memory import InMemorySaver

from app.agents_platform.evals.measure_checkpoint_volume import (
    QUESTIONS,
    measure_conversation,
    run_questions,
    summarize,
)
from app.ai.checkpoint_metering import MeteredInMemorySaver, VolumeMeter, metered_postgres_saver_class
from app.core.metrics import CHECKPOINT_OPERATIONS, CHECKPOINT_SERIALIZED_BYTES, CHECKPOINT_WRITES


async def test_a_conversation_is_counted_per_question_and_the_totals_add_up():
    results = await measure_conversation(QUESTIONS[:3])

    assert len(results) == 3
    for r in results:
        assert r.puts >= 3 and r.put_writes >= 1 and r.pending_writes >= r.put_writes and r.total_bytes > 0
    assert sum(r.total_bytes for r in results) > max(r.total_bytes for r in results)


async def test_the_prometheus_counters_move_by_what_the_meter_counted():
    puts = CHECKPOINT_OPERATIONS.labels(op="put")._value.get()
    writes = CHECKPOINT_WRITES._value.get()
    nbytes = CHECKPOINT_SERIALIZED_BYTES.labels(op="put")._value.get() + CHECKPOINT_SERIALIZED_BYTES.labels(op="put_writes")._value.get()

    (result,) = await measure_conversation(QUESTIONS[:1])

    assert CHECKPOINT_OPERATIONS.labels(op="put")._value.get() - puts == result.puts
    assert CHECKPOINT_WRITES._value.get() - writes == result.pending_writes
    after = CHECKPOINT_SERIALIZED_BYTES.labels(op="put")._value.get() + CHECKPOINT_SERIALIZED_BYTES.labels(op="put_writes")._value.get()
    assert after - nbytes == result.total_bytes


async def test_metering_does_not_change_what_is_stored_or_answered():
    plain, metered = InMemorySaver(), MeteredInMemorySaver(meter=VolumeMeter())
    finals = []
    for saver in (plain, metered):
        results, final = await run_questions(QUESTIONS[:2], saver=saver, thread="t")
        finals.append(final)
    assert finals[0]["answer"] == finals[1]["answer"] and finals[0]["route"] == finals[1]["route"]
    assert len(list(plain.list({"configurable": {"thread_id": "t"}}))) == len(list(metered.list({"configurable": {"thread_id": "t"}})))


def test_the_summary_reports_mean_and_max():
    from app.agents_platform.evals.measure_checkpoint_volume import QuestionVolume

    rows = [QuestionVolume("a", 4, 2, 5, 100, 50), QuestionVolume("b", 6, 4, 9, 300, 150)]
    summary = summarize(rows)
    assert summary["mean_total_bytes"] == 300 and summary["max_total_bytes"] == 450 and summary["mean_puts"] == 5.0


def test_the_postgres_saver_class_keeps_the_real_saver_as_its_base():
    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

    assert issubclass(metered_postgres_saver_class(), AsyncPostgresSaver)
