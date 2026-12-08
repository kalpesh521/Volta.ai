"""The alert worker and the notification API around it: one tick on a fake clock, de-duplication, Check now, read-all, paging."""
from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.modules.assistant.notifications.deliver import save_notification
from app.modules.assistant.notifications.models import HomeAlertState, HomeNotification
from app.modules.energy.service import EnergyService
from app.modules.energy.store import energy_store
from app.workers.alerts import AlertWorker, AlertWorkerSettings
from tests.assistant_helpers import auth_headers, ingest, make_tick
from tests.onboarding_helpers import complete_hybrid_onboarding

NIGHT = datetime(2026, 12, 4, 17, 30, tzinfo=timezone.utc)  # 23:00 IST: no daylight rules


def scope_of(db):
    @asynccontextmanager
    async def scope():
        yield db
        await db.flush()

    return scope


async def home(client, email="alerts@example.com"):
    headers = await auth_headers(client, email)
    household_id = await complete_hybrid_onboarding(client, headers)  # 10 kWh battery, 20 % reserve, 5 kW sanctioned
    return headers, household_id


def worker(db, clock):
    return AlertWorker(EnergyService(energy_store), AlertWorkerSettings(), session=scope_of(db), clock=clock)


async def rows(db, kind=None):
    query = select(HomeNotification)
    if kind:
        query = query.where(HomeNotification.kind == kind)
    return list((await db.execute(query)).scalars())


async def test_one_tick_raises_the_outage_without_anyone_pressing_check_now(client, db_session):
    _, hid = await home(client)
    await ingest(client, make_tick(NIGHT, household_id=hid, grid_status="outage", soc=60.0, solar_kw=0.0, charge_kw=0.0,
                                   discharge_kw=1.5, import_kw=0.0))
    summary = await worker(db_session, lambda: NIGHT + timedelta(seconds=30)).run_pass()

    assert summary.outcomes["alerted"] == 1
    (outage,) = await rows(db_session, "grid_outage")
    assert outage.priority == "critical" and outage.household_id == hid
    state = await db_session.get(HomeAlertState, hid)
    assert "grid_outage" in state.state["latched"]


async def test_the_next_tick_does_not_repeat_and_restoration_is_reported(client, db_session):
    _, hid = await home(client)
    t = NIGHT
    await ingest(client, make_tick(t, household_id=hid, grid_status="outage", solar_kw=0.0, charge_kw=0.0))
    await worker(db_session, lambda: t).run_pass()
    await worker(db_session, lambda: t + timedelta(minutes=1)).run_pass()
    assert len(await rows(db_session, "grid_outage")) == 1

    await ingest(client, make_tick(t + timedelta(minutes=30), household_id=hid, solar_kw=0.0, charge_kw=0.0))
    await worker(db_session, lambda: t + timedelta(minutes=30)).run_pass()
    (restored,) = await rows(db_session, "grid_restored")
    assert "30 min" in restored.body


async def test_a_home_without_readings_is_quiet_not_an_error(client, db_session):
    await home(client)
    summary = await worker(db_session, lambda: NIGHT).run_pass()
    assert summary.errors == 0 and summary.outcomes["quiet"] == 1


async def test_one_failing_home_does_not_stop_the_pass(client, db_session, monkeypatch):
    _, hid = await home(client)
    w = worker(db_session, lambda: NIGHT)

    async def broken(*_a, **_k):
        raise RuntimeError("boom")

    monkeypatch.setattr(w, "evaluate_home", broken)
    summary = await w.run_pass()
    assert summary.errors == 1


async def test_serve_stops_when_asked(client, db_session):
    w = worker(db_session, lambda: NIGHT)
    w.stop.set()
    await w.serve()  # returns at once instead of looping


# ---- de-duplication ---------------------------------------------------------------------------------------------------
async def test_unique_index_refuses_a_second_open_alert_of_a_kind(db_session):
    import uuid

    user_id = uuid.uuid4()
    first = await save_notification(db_session, user_id=user_id, household_id="home_dup", kind="inverter_offline",
                                    title="t", body="b", dedupe="none")
    second = await save_notification(db_session, user_id=user_id, household_id="home_dup", kind="inverter_offline",
                                     title="t", body="b", dedupe="none")  # bypasses the read check: the index stops it
    assert first is not None and second is None
    rule = await save_notification(db_session, user_id=user_id, household_id="home_dup", kind="inverter_offline",
                                   title="t", body="b", dedupe="none", ref_id="rule-1")
    assert rule is not None  # a user rule's notification (ref_id) is not limited


async def test_today_dedupe_uses_the_homes_ist_day_not_utc(db_session):
    import uuid

    user_id = uuid.uuid4()
    # 23:00 IST on the 4th and 06:00 IST on the 5th fall on the same UTC day but on two IST days.
    late = datetime(2026, 12, 4, 17, 30, tzinfo=timezone.utc)
    early = datetime(2026, 12, 5, 0, 30, tzinfo=timezone.utc)
    kw = dict(user_id=user_id, household_id="home_day", kind="daily_energy_summary_ready", title="t", body="b", dedupe="today")
    assert await save_notification(db_session, now=late, **kw) is not None
    assert await save_notification(db_session, now=late + timedelta(minutes=30), **kw) is None
    assert await save_notification(db_session, now=early, **kw) is not None


# ---- API ----------------------------------------------------------------------------------------------------------------
async def test_check_now_runs_the_same_step_and_never_duplicates_the_worker(client, db_session):
    headers, hid = await home(client)
    now = datetime.now(timezone.utc)
    await ingest(client, make_tick(now, household_id=hid, grid_status="outage", solar_kw=0.0, charge_kw=0.0))
    first = await client.post("/assistant/notifications/scan", headers=headers)
    assert first.status_code == 200, first.text
    assert "grid_outage" in {item["kind"] for item in first.json()}
    again = await client.post("/assistant/notifications/scan", headers=headers)
    assert "grid_outage" not in {item["kind"] for item in again.json()}
    await worker(db_session, lambda: now + timedelta(seconds=10)).run_pass()
    assert len(await rows(db_session, "grid_outage")) == 1


async def test_summary_counts_only_unread_alerts_and_read_all_clears_them(client, db_session):
    headers, hid = await home(client)
    user_id = (await rows_users(db_session))[0]
    for kind in ("grid_outage", "inverter_offline"):
        await save_notification(db_session, user_id=user_id, household_id=hid, kind=kind, title=kind, body="b")
    await save_notification(db_session, user_id=user_id, household_id=hid, kind="daily_energy_summary_ready",
                            title="Summary", body="b", dedupe="today")

    listed = (await client.get("/assistant/notifications", headers=headers)).json()
    assert {item["kind"]: item["category"] for item in listed}["daily_energy_summary_ready"] == "update"
    counts = (await client.get("/assistant/notifications/summary", headers=headers)).json()
    assert counts == {"unread_alerts": 2, "unread_updates": 1}

    done = await client.post("/assistant/notifications/read-all", params={"household_id": hid, "category": "alert"},
                             headers=headers)
    assert done.status_code == 200 and done.json() == {"updated": 2}
    counts = (await client.get("/assistant/notifications/summary", headers=headers)).json()
    assert counts == {"unread_alerts": 0, "unread_updates": 1}


async def rows_users(db):
    from app.modules.onboarding.models import SolarSystem

    return [row[0] for row in (await db.execute(select(SolarSystem.user_id))).all()]


async def test_paging_goes_past_the_first_50(client, db_session):
    headers, hid = await home(client)
    user_id = (await rows_users(db_session))[0]
    base = datetime(2026, 12, 1, tzinfo=timezone.utc)
    for i in range(60):
        db_session.add(HomeNotification(user_id=user_id, household_id=hid, kind="automation_alert", priority="info",
                                        title=f"n{i}", body="b", created_at=base + timedelta(minutes=i)))
    await db_session.flush()
    first = (await client.get("/assistant/notifications", headers=headers)).json()
    assert len(first) == 50 and first[0]["title"] == "n59"
    second = (await client.get("/assistant/notifications", params={"before": first[-1]["created_at"]}, headers=headers)).json()
    assert [item["title"] for item in second] == [f"n{i}" for i in range(9, -1, -1)]
    alerts_only = (await client.get("/assistant/notifications", params={"category": "update"}, headers=headers)).json()
    assert alerts_only == []


@pytest.mark.parametrize("bad", [{"limit": 0}, {"limit": 101}, {"category": "spam"}])
async def test_list_parameters_are_validated(client, bad):
    headers, _ = await home(client)
    response = await client.get("/assistant/notifications", params=bad, headers=headers)
    assert response.status_code == 400
