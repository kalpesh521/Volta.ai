"""
The Reporter below and above the engine: one run for a home, the storage rules, the HTTP API and the cron job.
Real Forecast-free history path (the energy service over a synthetic home), in-memory SQLite, a fake polishing model only.
"""
from __future__ import annotations

import asyncio
import uuid
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from app.agents_platform.ambient.common import HouseholdTarget
from app.agents_platform.ambient.narration import DeterministicNarrator, LlmNarrator
from app.agents_platform.ambient.reporter.engine import build_report
from app.agents_platform.ambient.reporter.models import ReportBody
from app.agents_platform.ambient.reporter.periods import PeriodKind, last_complete_period, previous_period
from app.agents_platform.ambient.reporter.render import render_html, render_text
from app.agents_platform.ambient.reporter.runner import ReporterRunner, RunResult
from app.agents_platform.ambient.reporter.service import (
    ReportAlreadyExistsError,
    ReportNotFoundError,
    ReportService,
)
from app.agents_platform.ambient.reporter.tables import ReportRow
from app.agents_platform.budgets.tiers import Tier
from app.agents_platform.evals.synthetic_home import (
    HOUSEHOLD,
    IST,
    SyntheticGateway,
    build_history,
    seeded_service,
    synthetic_profile,
)
from app.ai.config import AISettings
from app.models.user import User
from app.modules.onboarding.models import SolarSystem
from app.workers.reporter import period_for, run_report_job
from tests.assistant_helpers import auth_headers
from tests.onboarding_helpers import complete_hybrid_onboarding
from tests.test_ambient_narration import FakePolisher
from tests.test_reporter_engine import HOSTILE, bill, hostile_body, week_days

NOW = datetime(2026, 11, 15, 19, 0, tzinfo=timezone.utc)  # Monday 16 November, 00:30 in Asia/Kolkata
WEEK = last_complete_period(PeriodKind.WEEKLY, date(2026, 11, 16))  # 9 to 15 November
BASE = "/v2/assistant/reports"


def config(**kw) -> AISettings:
    return AISettings(_env_file=None, **kw)


async def gateway(*, days=24, end=datetime(2026, 11, 15, 23, 0, tzinfo=IST), records=True, profile=None) -> SyntheticGateway:
    history = build_history(end, days=days, interval_minutes=60) if records else []
    return SyntheticGateway(await seeded_service(history), HOUSEHOLD, profile=profile or synthetic_profile())


def runner_for(gw, *, narrator=None, **cfg) -> ReporterRunner:
    async def factory(db, target):
        return gw

    return ReporterRunner(energy=None, narrator=narrator or DeterministicNarrator(), settings=config(**cfg), clock=lambda: NOW, gateway_factory=factory)


async def make_user(db, tier="plus") -> User:
    user = User(email=f"{uuid.uuid4().hex}@example.com", name="T", hashed_password=None, plan_tier=tier)
    db.add(user)
    await db.flush()
    return user


def target(user, home=HOUSEHOLD) -> HouseholdTarget:
    return HouseholdTarget(user_id=user.id, household_id=home, tier=Tier.PLUS)


async def reports(db, home=HOUSEHOLD):
    return list((await db.execute(select(ReportRow).where(ReportRow.household_id == home))).scalars())


def stored_body(row: ReportRow) -> ReportBody:
    return ReportBody.model_validate_json(row.body_json)


# ----------------------------------------------------------------------------- one home, one period


async def test_a_weekly_report_is_built_from_the_energy_history_stored_and_rendered(db_session):
    user = await make_user(db_session)
    gw = await gateway()

    result = await runner_for(gw).run(db_session, target(user), WEEK)

    assert result == RunResult("generated")
    (row,) = await reports(db_session)
    body = stored_body(row)
    assert (row.period_kind, row.period_key, row.period_start, row.period_end) == ("weekly", "2026-W46", WEEK.start, WEEK.end)
    assert body.coverage.days_with_data == 7 and body.comparison is not None and body.comparison.previous_days_with_data == 7
    expected_generation = 0.0
    for d in WEEK.days:
        expected_generation += (await gw.daily(d)).solar_generation_kwh
    assert body.totals.generation_kwh == pytest.approx(expected_generation, abs=0.1), "the totals are the sum of the energy service's own daily totals"
    assert body.bill is not None and body.unverified is True and row.unverified is True
    # The synthetic home is net metered and exported more than it imported: nothing to pay, the rest is banked.
    assert body.bill.settlement == "net_metering" and body.bill.total_inr == 0.0 and body.bill.banked_units_out_kwh > 0
    assert row.html.startswith("<!doctype html>") and body.label in row.html and body.label in row.plain_text
    assert row.narration == "deterministic" and row.timezone == "Asia/Kolkata"


async def test_a_monthly_report_covers_the_calendar_month_and_compares_with_the_one_before(db_session):
    user = await make_user(db_session)
    gw = await gateway(days=70)
    october = last_complete_period(PeriodKind.MONTHLY, date(2026, 11, 1))

    await runner_for(gw).run(db_session, target(user), october)

    (row,) = await reports(db_session)
    body = stored_body(row)
    assert row.period_key == "2026-10" and (row.period_start, row.period_end) == (date(2026, 10, 1), date(2026, 10, 31))
    assert body.coverage.days_expected == 31 and body.comparison.previous_label == "September 2026"


async def test_running_the_same_period_again_does_nothing(db_session):
    user = await make_user(db_session)

    class Counting(DeterministicNarrator):
        calls = 0

        async def narrate(self, items, *, purpose):
            Counting.calls += 1
            return await super().narrate(items, purpose=purpose)

    runner = runner_for(await gateway(), narrator=Counting())
    await runner.run(db_session, target(user), WEEK)
    first = (await reports(db_session))[0]

    again = await runner.run(db_session, target(user), WEEK)

    assert again == RunResult("skipped") and Counting.calls == 1
    rows = await reports(db_session)
    assert len(rows) == 1 and rows[0].id == first.id and rows[0].created_at == first.created_at
    next_week = last_complete_period(PeriodKind.WEEKLY, date(2026, 11, 23))
    assert (await runner.run(db_session, target(user), next_week)).outcome in {"no_data", "generated"}, "a different period is a different report"


async def test_a_period_with_no_readings_stores_nothing_so_a_later_run_with_data_can_fill_it(db_session):
    user = await make_user(db_session)

    result = await runner_for(await gateway(records=False)).run(db_session, target(user), WEEK)

    assert result == RunResult("no_data") and await reports(db_session) == []


async def test_missing_days_are_reported_as_missing_and_the_report_still_stands(db_session):
    user = await make_user(db_session)
    gw = await gateway(days=4, end=datetime(2026, 11, 12, 23, 0, tzinfo=IST))  # readings for 9 to 12 November only

    await runner_for(gw).run(db_session, target(user), WEEK)

    body = stored_body((await reports(db_session))[0])
    assert body.coverage.days_with_data == 4 and any("Only 4 of 7 days" in w for w in body.warnings)
    assert body.bill.days == 4, "the bill is prorated to the days that were measured"


async def test_an_off_grid_home_gets_a_report_without_a_bill(db_session):
    user = await make_user(db_session)
    profile = synthetic_profile().model_copy(update={"grid_available": False})

    await runner_for(await gateway(profile=profile)).run(db_session, target(user), WEEK)

    assert stored_body((await reports(db_session))[0]).bill is None


async def test_a_grounded_polish_is_stored_and_shown_escaped_and_a_bad_one_is_not(db_session):
    user = await make_user(db_session)
    gw = await gateway()
    probe = await runner_for(gw).run(db_session, target(user), WEEK)
    deterministic = stored_body((await reports(db_session))[0]).narrative
    await db_session.execute(ReportRow.__table__.delete())
    assert probe.outcome == "generated"

    good = FakePolisher({"narrative": "Heads up! " + deterministic})
    await runner_for(gw, narrator=LlmNarrator(good)).run(db_session, target(user), WEEK)
    (row,) = await reports(db_session)
    assert row.narration == "llm" and stored_body(row).narrative == "Heads up! " + deterministic and "Heads up!" in row.html
    assert len(good.calls) == 1, "one model call per report"

    await db_session.execute(ReportRow.__table__.delete())
    for bad_text in (deterministic + " That is 9999 kWh.", "<script>alert(1)</script> " + deterministic):
        await runner_for(gw, narrator=LlmNarrator(FakePolisher({"narrative": bad_text}))).run(db_session, target(user), WEEK)
        (row,) = await reports(db_session)
        assert row.narration == "deterministic" and stored_body(row).narrative == deterministic
        await db_session.execute(ReportRow.__table__.delete())


async def test_losing_the_race_to_a_concurrent_run_is_a_skip(db_session, monkeypatch):
    async def lost(self, *a, **k):
        raise ReportAlreadyExistsError("2026-W46")

    monkeypatch.setattr(ReportService, "store", lost)
    user = await make_user(db_session)

    assert await runner_for(await gateway()).run(db_session, target(user), WEEK) == RunResult("skipped")


async def test_an_unknown_home_is_skipped(db_session):
    user = await make_user(db_session)

    async def nobody(db, t):
        return None

    runner = ReporterRunner(energy=None, narrator=DeterministicNarrator(), settings=config(), clock=lambda: NOW, gateway_factory=nobody)
    assert await runner.run(db_session, target(user), WEEK) == RunResult("skipped")


# ----------------------------------------------------------------------------- storage


def sample_body(period=WEEK) -> ReportBody:
    return build_report(period=period, timezone="Asia/Kolkata", days=week_days(period), previous_days=week_days(previous_period(period)),
                        previous_period=previous_period(period), bill=bill())


async def put(db, user, body=None, *, home="home_rep", period=WEEK, now=NOW):
    body = body or sample_body(period)
    return await ReportService(db, clock=lambda: now).store(
        HouseholdTarget(user.id, home, Tier.PLUS), period, body, html=render_html(body), text=render_text(body)
    )


async def test_one_report_per_home_and_period(db_session):
    user = await make_user(db_session)
    await put(db_session, user)
    with pytest.raises(ReportAlreadyExistsError):
        await put(db_session, user)
    assert (await db_session.execute(select(func.count()).select_from(ReportRow))).scalar_one() == 1
    await put(db_session, user, home="home_other")  # another home, same period
    await put(db_session, user, period=previous_period(WEEK))  # same home, another period


async def test_reads_are_scoped_to_the_owner_and_the_home(db_session):
    owner, stranger = await make_user(db_session), await make_user(db_session)
    row = await put(db_session, owner)
    service = ReportService(db_session)

    assert (await service.get(owner.id, "home_rep", row.id)).id == row.id
    with pytest.raises(ReportNotFoundError):
        await service.get(stranger.id, "home_rep", row.id)
    with pytest.raises(ReportNotFoundError):
        await service.get(owner.id, "home_other", row.id)
    with pytest.raises(ReportNotFoundError):
        await service.get(owner.id, "home_rep", uuid.uuid4())
    assert await service.list(stranger.id, "home_rep") == []


async def test_list_is_newest_period_first_and_can_filter_by_kind(db_session):
    user = await make_user(db_session)
    await put(db_session, user, period=previous_period(WEEK))
    await put(db_session, user)
    october = last_complete_period(PeriodKind.MONTHLY, date(2026, 11, 1))
    await put(db_session, user, period=october, body=sample_body(october))

    listed = await ReportService(db_session).list(user.id, "home_rep")
    assert [r.period_end for r in listed] == sorted((r.period_end for r in listed), reverse=True)
    assert listed[0].period_key == "2026-W46"
    assert {r.period_kind for r in await ReportService(db_session).list(user.id, "home_rep", kind="monthly")} == {"monthly"}
    assert len(await ReportService(db_session).list(user.id, "home_rep", limit=1)) == 1


async def test_retention_removes_only_reports_older_than_the_window_and_erasure_only_the_users_own(db_session):
    a, b = await make_user(db_session), await make_user(db_session)
    old = await put(db_session, a, period=previous_period(WEEK), now=NOW - timedelta(days=500))
    keep = await put(db_session, a, now=NOW - timedelta(days=10))
    other = await put(db_session, b, home="home_b", now=NOW)

    assert await ReportService(db_session, clock=lambda: NOW).purge(400) == 1
    left = {r.id for r in (await db_session.execute(select(ReportRow))).scalars()}
    assert left == {keep.id, other.id} and old.id not in left

    assert await ReportService(db_session).erase_user(a.id) == 1
    assert {r.id for r in (await db_session.execute(select(ReportRow))).scalars()} == {other.id}


# ----------------------------------------------------------------------------- HTTP


async def home(client, email: str) -> tuple[dict[str, str], str]:
    headers = await auth_headers(client, email)
    household_id = await complete_hybrid_onboarding(client, headers)
    return headers, household_id


async def user_id(db_session, email):
    return (await db_session.execute(select(User.id).where(User.email == email))).scalar_one()


async def test_the_api_needs_a_login_and_a_finished_onboarding(client):
    assert (await client.get(BASE)).status_code == 401
    assert (await client.get(f"{BASE}/{uuid.uuid4()}/html")).status_code == 401
    headers = await auth_headers(client, "rep-noboard@example.com")
    assert (await client.get(BASE, headers=headers)).status_code == 403


async def test_list_get_html_and_text_serve_the_stored_report(client, db_session):
    headers, household_id = await home(client, "rep-api@example.com")
    uid = await user_id(db_session, "rep-api@example.com")
    row = await put(db_session, await db_session.get(User, uid), home=household_id)

    listed = (await client.get(BASE, headers=headers)).json()
    assert listed["household_id"] == household_id and listed["count"] == 1
    item = listed["items"][0]
    assert item["id"] == str(row.id) and item["kind"] == "weekly" and item["period_key"] == "2026-W46" and item["unverified"] is True
    assert item["generation_kwh"] == 70.0 and item["self_consumption_percent"] == 80.0
    assert (await client.get(f"{BASE}?kind=monthly", headers=headers)).json()["count"] == 0

    full = (await client.get(f"{BASE}/{row.id}", headers=headers)).json()
    assert full["body"]["totals"]["generation_kwh"] == 70.0 and full["body"]["bill"]["tariff_verified"] is False

    page = await client.get(f"{BASE}/{row.id}/html", headers=headers)
    assert page.status_code == 200 and page.headers["content-type"].startswith("text/html")
    assert "default-src 'none'" in page.headers["content-security-policy"] and page.headers["x-content-type-options"] == "nosniff"
    assert "no-store" in page.headers["cache-control"] and "<h1>" in page.text

    text = await client.get(f"{BASE}/{row.id}/text", headers=headers)
    assert text.status_code == 200 and text.headers["content-type"].startswith("text/plain") and "Estimated grid cost" in text.text


async def test_a_stored_report_with_hostile_text_is_served_escaped(client, db_session):
    headers, household_id = await home(client, "rep-xss@example.com")
    user = await db_session.get(User, await user_id(db_session, "rep-xss@example.com"))
    body = hostile_body()
    await ReportService(db_session).store(HouseholdTarget(user.id, household_id, Tier.PLUS), WEEK, body, html=render_html(body), text=render_text(body))
    (row,) = await reports(db_session, household_id)

    page = (await client.get(f"{BASE}/{row.id}/html", headers=headers)).text

    assert "<script" not in page and "<img" not in page and "&lt;script&gt;" in page and HOSTILE not in page


async def test_another_users_report_is_a_404_everywhere_and_never_a_403(client, db_session):
    _, owner_home = await home(client, "rep-owner@example.com")
    stranger_headers, _ = await home(client, "rep-stranger@example.com")
    owner = await db_session.get(User, await user_id(db_session, "rep-owner@example.com"))
    row = await put(db_session, owner, home=owner_home)

    for suffix in ("", "/html", "/text"):
        response = await client.get(f"{BASE}/{row.id}{suffix}", headers=stranger_headers)
        assert response.status_code == 404 and response.json()["error"]["code"] == "report_not_found", suffix
    assert (await client.get(BASE, headers=stranger_headers)).json()["count"] == 0
    assert (await client.get(f"{BASE}?household_id={owner_home}", headers=stranger_headers)).status_code == 404
    assert (await client.get(f"{BASE}/{uuid.uuid4()}", headers=stranger_headers)).status_code == 404


async def test_malformed_input_is_a_400(client, db_session):
    headers, _ = await home(client, "rep-validation@example.com")
    for url in (f"{BASE}/nope", f"{BASE}/nope/html", f"{BASE}/nope/text", f"{BASE}?kind=daily", f"{BASE}?limit=0", f"{BASE}?limit=101"):
        response = await client.get(url, headers=headers)
        assert response.status_code == 400 and response.json()["error"]["code"] == "validation_error", url


# ----------------------------------------------------------------------------- the cron job


def session_scope_for(db):
    @asynccontextmanager
    async def scope():
        yield db
        await db.flush()

    return scope


async def make_homes(db, n: int) -> list[str]:
    ids = []
    for i in range(n):
        user = await make_user(db)
        home = f"home_job{i:02d}"
        db.add(SolarSystem(user_id=user.id, household_id=home, is_primary=True, panel_type="Monocrystalline", panel_qty=10,
                           system_type="Hybrid", inverter_brand="Growatt", inverter_capacity_kw=5, is_complete=True))
        ids.append(home)
    await db.flush()
    return sorted(ids)


class StubRunner:
    def __init__(self, behaviour=None, delay=0.0):
        self.seen: list[str] = []
        self.behaviour, self.delay = behaviour or {}, delay
        self.running = self.peak = 0
        self._write = asyncio.Lock()  # the stubs share the test's one session

    async def run(self, db, target, period):
        self.running += 1
        self.peak = max(self.peak, self.running)
        try:
            self.seen.append(target.household_id)
            await asyncio.sleep(self.delay)
            action = self.behaviour.get(target.household_id)
            if isinstance(action, Exception):
                raise action
            if action == "hang":
                await asyncio.sleep(5)
            async with self._write:
                db.add(ReportRow(user_id=target.user_id, household_id=target.household_id, period_kind=period.kind.value, period_key=period.key,
                                 period_start=period.start, period_end=period.end, timezone="x", body_json="{}", html="", plain_text=""))
                await db.flush()
            return RunResult("generated")
        finally:
            self.running -= 1


JOB_DEADLINE_SECONDS = 15  # generous for the work, short enough that a job which loops fails the test instead of hanging the suite


async def run_with_deadline(*args, **kwargs):
    """The job under a deadline: a paging bug (a page that never advances) fails the test in seconds, it does not hang CI (4.4i)."""
    try:
        return await asyncio.wait_for(run_report_job(*args, **kwargs), timeout=JOB_DEADLINE_SECONDS)
    except asyncio.TimeoutError:
        pytest.fail(f"the report job was still running after {JOB_DEADLINE_SECONDS} s: its paging is probably not advancing")


async def test_the_job_walks_every_home_in_pages_and_isolates_failures(db_session):
    ids = await make_homes(db_session, 5)
    stub = StubRunner({ids[1]: RuntimeError("boom"), ids[3]: "hang"})

    summary = await run_with_deadline(stub, WEEK, config(AI_REPORTER_BATCH_SIZE=2, AI_REPORTER_CONCURRENCY=2, AI_RECOMMENDER_HOUSEHOLD_TIMEOUT_SECONDS=0.1),
                                      session=session_scope_for(db_session), clock=lambda: NOW)

    assert stub.seen == ids or sorted(stub.seen) == ids, "three pages of two, then done: every home exactly once"
    assert summary.outcomes["generated"] == 3 and summary.outcomes["error"] == 1 and summary.outcomes["timeout"] == 1 and summary.errors == 2


async def test_a_page_that_does_not_advance_stops_the_job_with_an_error_instead_of_looping(db_session, monkeypatch, caplog):
    from app.workers import reporter as worker

    ids = await make_homes(db_session, 3)
    targets = [HouseholdTarget(user_id=uuid.uuid4(), household_id=home, tier=Tier.PLUS) for home in ids[:2]]
    pages_asked = []

    async def stuck(db, period, *, after, limit, household_id=None):
        pages_asked.append(after)
        return list(targets)  # the same two homes whatever the cursor says: a query that ignores `after`

    monkeypatch.setattr(worker, "homes_without_report", stuck)
    stub = StubRunner()

    with caplog.at_level("ERROR", logger="volta.reporter.worker"):
        summary = await run_with_deadline(stub, WEEK, config(AI_REPORTER_BATCH_SIZE=2), session=session_scope_for(db_session), clock=lambda: NOW)

    assert pages_asked == [None, ids[1]], "the second page was fetched once, found not to advance, and the job stopped"
    assert sorted(stub.seen) == ids[:2], "each home was handled once, not again"
    assert summary.errors == 1 and "did not advance" in caplog.text, "the exit status turns non-zero, and the log says why"


async def test_a_page_with_a_home_at_or_before_the_cursor_is_not_advancing_even_if_its_last_home_is_new(db_session, monkeypatch):
    from app.workers import reporter as worker

    ids = await make_homes(db_session, 3)
    by_id = {home: HouseholdTarget(user_id=uuid.uuid4(), household_id=home, tier=Tier.PLUS) for home in ids}
    pages = iter([[by_id[ids[0]], by_id[ids[1]]], [by_id[ids[1]], by_id[ids[2]]]])  # the second page repeats ids[1]

    async def ignoring_cursor(db, period, *, after, limit, household_id=None):
        return next(pages, [])

    monkeypatch.setattr(worker, "homes_without_report", ignoring_cursor)
    stub = StubRunner()

    summary = await run_with_deadline(stub, WEEK, config(AI_REPORTER_BATCH_SIZE=2), session=session_scope_for(db_session), clock=lambda: NOW)

    assert stub.seen.count(ids[1]) == 1 and summary.errors == 1


async def test_running_the_job_twice_only_fills_what_is_missing(db_session):
    ids = await make_homes(db_session, 3)
    first_stub, second_stub = StubRunner({ids[0]: RuntimeError("fails the first time")}), StubRunner()
    cfg = config(AI_REPORTER_BATCH_SIZE=10)

    await run_with_deadline(first_stub, WEEK, cfg, session=session_scope_for(db_session), clock=lambda: NOW)
    second = await run_with_deadline(second_stub, WEEK, cfg, session=session_scope_for(db_session), clock=lambda: NOW)
    third_stub = StubRunner()
    third = await run_with_deadline(third_stub, WEEK, cfg, session=session_scope_for(db_session), clock=lambda: NOW)

    assert second_stub.seen == [ids[0]] and second.outcomes["generated"] == 1, "only the home that failed is retried"
    assert third_stub.seen == [] and third.total == 0
    assert (await db_session.execute(select(func.count()).select_from(ReportRow))).scalar_one() == 3


async def test_the_job_never_exceeds_the_concurrency_setting_and_can_target_one_home(db_session):
    ids = await make_homes(db_session, 6)
    stub = StubRunner(delay=0.02)
    await run_with_deadline(stub, WEEK, config(AI_REPORTER_CONCURRENCY=2), session=session_scope_for(db_session), clock=lambda: NOW)
    assert len(stub.seen) == 6 and stub.peak == 2

    one = StubRunner()
    await run_report_job(one, previous_period(WEEK), config(), session=session_scope_for(db_session), household_id=ids[2], clock=lambda: NOW)
    assert one.seen == [ids[2]]


async def test_a_stop_signal_ends_the_job_without_starting_more_homes(db_session):
    await make_homes(db_session, 4)
    stop = asyncio.Event()
    stub = StubRunner()
    stop.set()

    summary = await run_report_job(stub, WEEK, config(), session=session_scope_for(db_session), stop=stop, clock=lambda: NOW)

    assert stub.seen == [] and summary.total == 0


async def test_the_job_applies_the_retention_rule(db_session, monkeypatch):
    await make_homes(db_session, 1)
    seen: list[int] = []

    async def purge(self, days):
        seen.append(days)
        return 0

    monkeypatch.setattr(ReportService, "purge", purge)
    await run_report_job(StubRunner(), WEEK, config(AI_REPORTS_RETENTION_DAYS=123), session=session_scope_for(db_session), clock=lambda: NOW)
    assert seen == [123]

    async def broken(self, days):
        raise RuntimeError("db hiccup")

    monkeypatch.setattr(ReportService, "purge", broken)
    await run_report_job(StubRunner(), previous_period(WEEK), config(), session=session_scope_for(db_session), clock=lambda: NOW)  # must not raise


async def test_the_job_with_the_real_runner_end_to_end(db_session):
    ids = await make_homes(db_session, 2)
    gw = await gateway()
    runner = runner_for(gw)

    # One at a time: both runs share the test's single session (production gives every home its own).
    summary = await run_report_job(runner, WEEK, config(AI_REPORTER_CONCURRENCY=1), session=session_scope_for(db_session), clock=lambda: NOW)

    assert summary.outcomes["generated"] == 2
    assert {r.household_id for r in (await db_session.execute(select(ReportRow))).scalars()} == set(ids)


def test_the_default_period_is_the_last_complete_one_in_the_service_zone():
    cfg = config()
    assert period_for(PeriodKind.WEEKLY, cfg, clock=lambda: NOW).key == "2026-W46", "00:30 Monday in India reports the week that just ended"
    assert period_for(PeriodKind.MONTHLY, cfg, clock=lambda: datetime(2026, 10, 31, 19, 0, tzinfo=timezone.utc)).key == "2026-10"
    assert period_for(PeriodKind.WEEKLY, cfg, clock=lambda: NOW, as_of=date(2026, 11, 23)).key == "2026-W47"


# ----------------------------------------------------------------------------- the always-on scheduler (--loop)


async def test_a_scheduler_tick_fills_last_week_and_last_month_once(db_session):
    from app.workers.reporter import run_schedule_pass

    ids = await make_homes(db_session, 2)
    stub = StubRunner()
    scope = session_scope_for(db_session)

    first = await asyncio.wait_for(run_schedule_pass(stub, config(), session=scope, clock=lambda: NOW), timeout=JOB_DEADLINE_SECONDS)
    assert first[PeriodKind.WEEKLY].outcomes["generated"] == 2 and first[PeriodKind.MONTHLY].outcomes["generated"] == 2
    rows = (await db_session.execute(select(ReportRow.period_kind, ReportRow.period_key).where(ReportRow.household_id.in_(ids)))).all()
    assert sorted({(k, key) for k, key in rows}) == [("monthly", "2026-10"), ("weekly", WEEK.key)], "the week just ended and October"

    stub.seen.clear()
    again = await asyncio.wait_for(run_schedule_pass(stub, config(), session=scope, clock=lambda: NOW), timeout=JOB_DEADLINE_SECONDS)
    assert stub.seen == [] and sum(again[PeriodKind.WEEKLY].outcomes.values()) == 0, "the next hourly tick sends nothing twice"


async def test_the_scheduler_survives_a_failed_tick_and_stops_on_signal(db_session, monkeypatch):
    from app.workers import reporter as worker

    ticks = []
    stop = asyncio.Event()

    async def flaky(runner, cfg, *, session, stop, clock):
        ticks.append(len(ticks))
        if len(ticks) == 1:
            raise RuntimeError("database restarting")
        stop.set()
        return {}

    monkeypatch.setattr(worker, "run_schedule_pass", flaky)
    cfg = config(AI_REPORTER_SCHEDULE_INTERVAL_SECONDS=60)
    monkeypatch.setattr(cfg, "AI_REPORTER_SCHEDULE_INTERVAL_SECONDS", 0.01)  # validation floor is 60 s; the test waits 10 ms

    await asyncio.wait_for(worker.serve_schedule(StubRunner(), cfg, stop, session=session_scope_for(db_session)), timeout=5)
    assert ticks == [0, 1], "the failed tick was logged, the loop waited one interval and tried again, then stopped on the signal"


def test_the_cli_needs_exactly_one_of_period_or_loop():
    from app.workers.reporter import main

    with pytest.raises(SystemExit):
        main([])
    with pytest.raises(SystemExit):
        main(["--period", "weekly", "--loop"])
