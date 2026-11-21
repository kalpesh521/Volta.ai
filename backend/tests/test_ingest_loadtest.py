"""The pieces of the ingest load-test script that need no broker or database (tracker 5.1a): the tick it publishes, its safety guard, its maths."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

from app.core.config import settings
from app.modules.energy.pipeline import process_telemetry_body

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "ingest_loadtest.py"
spec = importlib.util.spec_from_file_location("ingest_loadtest", SCRIPT)
loadtest = importlib.util.module_from_spec(spec)
sys.modules["ingest_loadtest"] = loadtest
spec.loader.exec_module(loadtest)


def test_the_tick_it_publishes_is_one_the_real_ingest_pipeline_accepts():
    import json

    decision = process_telemetry_body(json.dumps(loadtest.sample_tick("home_lt-1", 3)).encode(), settings.ENERGY_BALANCE_TOLERANCE_KW)
    assert decision.action == "ack" and decision.record is not None and decision.record.household_id == "home_lt-1"


def test_each_minute_of_a_household_is_a_distinct_row():
    keys = {(t["household_id"], t["timestamp"]) for h in ("a", "b") for m in range(5) for t in [loadtest.sample_tick(h, m)]}
    assert len(keys) == 10


@pytest.mark.parametrize("database", ["volta_ts", "volta_auth", "production", "tsdb"])
def test_it_refuses_a_database_that_is_not_a_scratch_one(database):
    with pytest.raises(SystemExit, match="must contain"):
        loadtest.check_scratch(f"postgresql+asyncpg://u:p@127.0.0.1:5433/{database}")


@pytest.mark.parametrize("database", ["volta_scratch_ts_b4", "my_loadtest"])
def test_it_accepts_a_scratch_or_loadtest_database(database):
    loadtest.check_scratch(f"postgresql+asyncpg://u:p@127.0.0.1:5433/{database}")


def test_percentiles():
    values = [float(v) for v in range(1, 101)]
    assert loadtest.percentile(values, 50) in (50.0, 51.0) and loadtest.percentile(values, 95) in (95.0, 96.0)
    assert loadtest.percentile(values, 100) == 100.0 and loadtest.percentile([], 50) == 0.0 and loadtest.percentile([7.0], 95) == 7.0


def test_the_private_topology_never_reuses_the_real_names_and_is_restored():
    real = {k: getattr(settings, k) for k in ("RABBITMQ_EXCHANGE", "RABBITMQ_QUEUE", "RABBITMQ_DLX", "RABBITMQ_DLQ")}
    topology = loadtest.Topology()
    other = loadtest.Topology()
    assert all(topology.names[k] != real[k] and topology.names[k].startswith("loadtest.") for k in real)
    assert topology.names != other.names
    topology.install()
    try:
        assert settings.RABBITMQ_QUEUE == topology.names["RABBITMQ_QUEUE"]
    finally:
        topology.restore()
    assert {k: getattr(settings, k) for k in real} == real


def test_the_command_line_rejects_nonsense_before_touching_anything(capsys):
    with pytest.raises(SystemExit):
        loadtest.main(["--timescale-url", "postgresql+asyncpg://u:p@h:5433/volta_scratch_x", "--rabbitmq-url", "amqp://x", "--ticks", "0"])
    with pytest.raises(SystemExit):
        loadtest.main(["--rabbitmq-url", "amqp://x"])  # the database is required


def test_the_table_lists_a_failed_run_as_not_complete():
    rows = [
        {"replicas": 1, "batch_size": 25, "ticks": 100, "complete": True, "dead_lettered": 0, "ticks_per_second": 450},
        {"replicas": 2, "batch_size": 1, "ticks": 100, "complete": False, "dead_lettered": 3, "ticks_per_second": 10},
    ]
    text = loadtest.render(rows)
    assert " yes " in text.splitlines()[1] and " NO " in text.splitlines()[2]
