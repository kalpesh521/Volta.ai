"""
Missing-data alerts and the daily summary after an outage of our own stack.

* inverter_offline is for real inverters only: a simulator (demo) home's gap is our pipeline being down.
* The alert worker holds missing-data alerts for a startup grace, and while every home is silent at once.
* The daily summary comes from the day's stored ticks, never from "today" counters a restarted producer reset to 0
  (2026-12-24 22:46 IST: every home was told "Solar made 0.0 kWh" after a day with seven hours of readings).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.modules.assistant.domain import alerts
from app.modules.assistant.domain.alerts import AlertState, daily_summary_draft, evaluate_home
from app.modules.assistant.domain.freshness import is_connector_source
from app.modules.assistant.notifications.models import HomeNotification
from app.modules.energy.service import EnergyService
from app.modules.energy.store import energy_store
from app.workers.alerts import AlertWorker, AlertWorkerSettings
from tests.assistant_helpers import auth_headers, ingest, make_tick
from tests.onboarding_helpers import complete_hybrid_onboarding
from tests.test_alert_rules_engine import HYBRID, NOON, obs
from tests.test_alert_worker import scope_of

IST = timezone(timedelta(hours=5, minutes=30))


def kinds_of(drafts) -> list[str]:
    return [d.kind for d in drafts]


# ---- domain: who can be "offline" --------------------------------------------------------------------------------------
def test_only_a_real_feed_is_a_connector_source():
    assert is_connector_source("solaredge") and is_connector_source("fronius") and is_connector_source("webhook")
    assert not is_connector_source("simulator") and not is_connector_source(" Simulator ")
    assert not is_connector_source(None) and not is_connector_source("")


def test_a_simulator_home_never_gets_inverter_offline_even_after_an_11_hour_gap():
    reading = NOON - timedelta(hours=11, minutes=19)
    for source in ("simulator", None):
        drafts, state = evaluate_home(HYBRID, obs(reading, data_source=source), AlertState(), NOON)
        assert "inverter_offline" not in kinds_of(drafts)
        assert "inverter_offline" not in state.latched


def test_a_connector_home_still_gets_inverter_offline():
    drafts, _ = evaluate_home(HYBRID, obs(NOON - timedelta(hours=2), data_source="solaredge"), AlertState(), NOON)
    (offline,) = [d for d in drafts if d.kind == "inverter_offline"]
    assert "2 h" in offline.body


def test_an_old_simulator_latch_clears_once_data_is_back():
    state = AlertState(latched={"inverter_offline": NOON - timedelta(hours=1)})
    _, state = evaluate_home(HYBRID, obs(NOON, data_source="simulator"), state, NOON)
    assert "inverter_offline" not in state.latched


def test_judge_gaps_false_holds_the_alert_without_firing_or_clearing():
    old = obs(NOON - timedelta(hours=2), data_source="fronius")
    drafts, state = evaluate_home(HYBRID, old, AlertState(), NOON, judge_gaps=False)
    assert "inverter_offline" not in kinds_of(drafts) and "inverter_offline" not in state.latched
    # An alert already open stays open while held (silence is not evidence it recovered) ...
    latched = AlertState(latched={"inverter_offline": NOON - timedelta(hours=1)})
    _, state = evaluate_home(HYBRID, old, latched, NOON, judge_gaps=False)
    assert "inverter_offline" in state.latched
    # ... and a fresh reading clears it even while held.
    _, state = evaluate_home(HYBRID, obs(NOON, data_source="fronius"), latched, NOON, judge_gaps=False)
    assert "inverter_offline" not in state.latched
    # Judged again, the same silence fires.
    drafts, _ = evaluate_home(HYBRID, old, AlertState(), NOON, judge_gaps=True)
    assert "inverter_offline" in kinds_of(drafts)


# ---- domain: the daily summary -----------------------------------------------------------------------------------------
def test_summary_of_a_fully_covered_day_quotes_the_totals():
    draft = daily_summary_draft(solar_kwh=7.4, home_kwh=4.6, reading_count=1200, covered_minutes=1200,
                                expected_minutes=1210)
    assert draft is not None and draft.kind == "daily_energy_summary_ready" and draft.dedupe == "today"
    assert draft.body.startswith("Solar made 7.4 kWh today, the home used 4.6 kWh.")


def test_summary_of_a_partly_covered_day_says_it_is_incomplete():
    draft = daily_summary_draft(solar_kwh=4.92, home_kwh=2.77, reading_count=23000, covered_minutes=430,
                                expected_minutes=1366)
    assert draft is not None
    assert "incomplete" in draft.body and "7 h 10 min" in draft.body
    assert "at least 4.9 kWh" in draft.body and "at least 2.8 kWh" in draft.body


def test_no_summary_without_enough_stored_data():
    assert daily_summary_draft(solar_kwh=0.0, home_kwh=0.0, reading_count=0, covered_minutes=0,
                               expected_minutes=1366) is None
    assert daily_summary_draft(solar_kwh=0.0, home_kwh=0.01, reading_count=840, covered_minutes=14,
                               expected_minutes=1366) is None


def test_a_reset_today_counter_marks_the_day_unreliable():
    """A producer restart mid-day resets solar_today to 0: that must not read as a day of no generation."""
    start = datetime(2026, 12, 4, 0, 0, tzinfo=IST).astimezone(timezone.utc)  # night: nothing else marks the day
    state = AlertState()
    for i, today in enumerate((2.0, 2.2, 2.4, 0.0, 0.1)):
        at = start + timedelta(minutes=i)
        _, state = evaluate_home(HYBRID, obs(at, solar_today_kwh=today), state, at)
    assert state.day_unreliable
    # A counter that only climbs keeps the day reliable.
    state = AlertState()
    for i, today in enumerate((2.0, 2.2, 2.4, 2.6)):
        at = start + timedelta(minutes=i)
        _, state = evaluate_home(HYBRID, obs(at, solar_today_kwh=today), state, at)
    assert not state.day_unreliable and state.prev_solar_today_kwh == 2.6


# ---- the worker, end to end on the test database -----------------------------------------------------------------------
async def home(client, email):
    headers = await auth_headers(client, email)
    return await complete_hybrid_onboarding(client, headers)


def worker(db, clock, *, grace: float = 0.0) -> AlertWorker:
    # One home at a time: the test shares one database session between homes.
    config = AlertWorkerSettings(STARTUP_GRACE_SECONDS=grace, CONCURRENCY=1)
    return AlertWorker(EnergyService(energy_store), config, session=scope_of(db), clock=clock)


async def rows(db, kind, household_id=None):
    query = select(HomeNotification).where(HomeNotification.kind == kind)
    if household_id:
        query = query.where(HomeNotification.household_id == household_id)
    return list((await db.execute(query)).scalars())


def tick(at: datetime, household_id: str, source: str = "simulator", **kw) -> dict:
    return {**make_tick(at, household_id=household_id, **kw), "data_source": source}


async def test_worker_simulator_home_after_an_overnight_stack_outage_gets_no_offline_alert(client, db_session):
    hid = await home(client, "sim-gap@example.com")
    await ingest(client, tick(NOON - timedelta(hours=11, minutes=19), hid))
    await worker(db_session, lambda: NOON).run_pass()
    assert await rows(db_session, "inverter_offline") == []


async def test_worker_connector_home_still_gets_the_offline_alert(client, db_session):
    hid = await home(client, "conn-gap@example.com")
    await ingest(client, tick(NOON - timedelta(hours=2), hid, source="solaredge"))
    await worker(db_session, lambda: NOON).run_pass()
    (offline,) = await rows(db_session, "inverter_offline")
    assert offline.household_id == hid


async def test_worker_startup_grace_holds_then_allows_the_offline_alert(client, db_session):
    hid = await home(client, "grace@example.com")
    await ingest(client, tick(NOON - timedelta(hours=2), hid, source="solaredge"))
    now = [NOON]
    w = worker(db_session, lambda: now[0], grace=900)
    await w.run_pass()
    now[0] = NOON + timedelta(minutes=10)
    await w.run_pass()
    assert await rows(db_session, "inverter_offline") == []  # still within 15 minutes of the worker's start
    now[0] = NOON + timedelta(minutes=16)
    await w.run_pass()
    assert len(await rows(db_session, "inverter_offline")) == 1


async def test_worker_startup_grace_lets_a_resumed_feed_avoid_the_alert(client, db_session):
    """The 2026-12-21 case for a connector home: the worker is up first, the poller delivers within the grace."""
    hid = await home(client, "resume@example.com")
    await ingest(client, tick(NOON - timedelta(hours=11), hid, source="fronius"))
    now = [NOON]
    w = worker(db_session, lambda: now[0], grace=900)
    await w.run_pass()
    await ingest(client, tick(NOON + timedelta(minutes=5), hid, source="fronius"))
    now[0] = NOON + timedelta(minutes=20)
    await w.run_pass()
    assert await rows(db_session, "inverter_offline") == []


async def test_worker_holds_offline_alerts_while_every_home_is_silent(client, db_session):
    first = await home(client, "silent-a@example.com")
    second = await home(client, "silent-b@example.com")
    for hid in (first, second):
        await ingest(client, tick(NOON - timedelta(hours=2), hid, source="solaredge"))
    w = worker(db_session, lambda: NOON)
    await w.run_pass()
    assert await rows(db_session, "inverter_offline") == []  # both at once: our pipeline, not two inverters
    # One home reports again: the other one's silence is now its own.
    await ingest(client, tick(NOON + timedelta(minutes=1), first, source="solaredge"))
    w._clock = lambda: NOON + timedelta(minutes=2)
    await w.run_pass()
    assert [r.household_id for r in await rows(db_session, "inverter_offline")] == [second]


async def test_worker_daily_summary_after_a_simulator_restart_is_not_zero(client, db_session):
    """
    Reproduces 2026-12-24: readings 11:00-18:00 IST, the stack down until 22:32, the restarted simulator's "today"
    counters back at 0, the summary due at the first fresh reading after 20:00.
    """
    hid = await home(client, "summary@example.com")
    day_start = datetime(2026, 12, 24, 11, 0, tzinfo=IST)
    for i in range(43):  # every 10 minutes, 11:00-18:00 IST: 430 covered minutes, 21.5 kWh solar, 10.75 kWh load
        at = day_start + timedelta(minutes=10 * i)
        t = tick(at, hid, solar_kw=3.0, load_kw=1.5)
        t.update(solar_energy_interval_kwh=0.5, home_consumption_interval_kwh=0.25,
                 solar_energy_today_kwh=0.5 * (i + 1), home_consumption_today_kwh=0.25 * (i + 1))
        await ingest(client, t)
    restart = datetime(2026, 12, 24, 22, 46, 14, tzinfo=IST)
    night = tick(restart, hid, solar_kw=0.0, load_kw=0.4, charge_kw=0.0, discharge_kw=0.0, import_kw=0.4, radiation=0.0)
    night.update(solar_energy_today_kwh=0.0, home_consumption_today_kwh=0.005703)  # the reset counters
    await ingest(client, night)

    await worker(db_session, lambda: datetime(2026, 12, 24, 22, 46, 25, tzinfo=IST)).run_pass()

    (summary,) = await rows(db_session, "daily_energy_summary_ready", hid)
    assert "0.0 kWh" not in summary.body
    assert "incomplete" in summary.body
    assert "at least 21.5 kWh" in summary.body and "at least 10.8 kWh" in summary.body


async def test_worker_daily_summary_is_skipped_when_the_day_has_almost_no_stored_data(client, db_session):
    hid = await home(client, "summary-empty@example.com")
    restart = datetime(2026, 12, 24, 22, 46, 14, tzinfo=IST)
    night = tick(restart, hid, solar_kw=0.0, load_kw=0.4, charge_kw=0.0, discharge_kw=0.0, import_kw=0.4, radiation=0.0)
    night.update(solar_energy_today_kwh=0.0, home_consumption_today_kwh=0.005703)
    await ingest(client, night)
    await worker(db_session, lambda: restart + timedelta(seconds=11)).run_pass()
    assert await rows(db_session, "daily_energy_summary_ready", hid) == []


def test_summary_thresholds_are_the_documented_ones():
    from app.modules.energy.daily_aggregate import PARTIAL_COVERAGE_THRESHOLD

    assert alerts.SUMMARY_COMPLETE_COVERAGE == PARTIAL_COVERAGE_THRESHOLD
