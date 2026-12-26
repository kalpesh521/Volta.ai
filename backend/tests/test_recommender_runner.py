"""
The Recommender run for one home and the worker around it, on real agents over a synthetic home and an in-memory database.
Only the polishing model is faked. The plan-tier rule, the idempotency and the failure isolation are proven here.
"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from app.agents_platform.ambient.common import HouseholdTarget
from app.agents_platform.ambient.narration import DeterministicNarrator, LlmNarrator, NarrationItem
from app.agents_platform.ambient.recommender import runner as runner_module
from app.agents_platform.ambient.recommender import signals as signals_module
from app.agents_platform.ambient.recommender.models import OPTIMIZER_KINDS
from app.agents_platform.ambient.recommender.runner import RecommenderRunner, RunResult
from app.agents_platform.ambient.recommender.service import RecommendationService, RunAlreadyRecordedError
from app.agents_platform.ambient.recommender.tables import RecommendationRow, RecommenderRun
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
from app.modules.assistant.notifications.models import HomeNotification
from app.modules.onboarding.models import SolarSystem
from app.workers.recommender import RecommenderWorker
from tests.test_ambient_narration import FakePolisher

NOW = datetime(2026, 11, 14, 17, 30, tzinfo=timezone.utc)  # 23:00 on 14 November in Asia/Kolkata
OPTIMIZER_VALUES = {k.value for k in OPTIMIZER_KINDS}


def config(**kw) -> AISettings:
    return AISettings(_env_file=None, **kw)


class CountingNarrator(DeterministicNarrator):
    def __init__(self) -> None:
        self.calls = 0

    async def narrate(self, items, *, purpose):
        self.calls += 1
        return await super().narrate(items, purpose=purpose)


async def make_gateway(*, days=8, clearness=None, records=True) -> SyntheticGateway:
    history = build_history(NOW.astimezone(IST), days=days, interval_minutes=15, clearness_by_day=clearness or [1.0] * (days - 1) + [0.4]) if records else []
    return SyntheticGateway(await seeded_service(history), HOUSEHOLD, profile=synthetic_profile())


def runner_for(gateway, *, narrator=None, clock=lambda: NOW, **cfg) -> RecommenderRunner:
    async def factory(db, target):
        return gateway

    return RecommenderRunner(energy=None, narrator=narrator or DeterministicNarrator(), settings=config(**cfg), clock=clock, gateway_factory=factory)


async def make_user(db, tier="plus") -> User:
    import uuid

    user = User(email=f"{uuid.uuid4().hex}@example.com", name="T", hashed_password=None, plan_tier=tier)
    db.add(user)
    await db.flush()
    return user


def target(user, tier=Tier.PLUS, home=HOUSEHOLD) -> HouseholdTarget:
    return HouseholdTarget(user_id=user.id, household_id=home, tier=tier)


async def rows_of(db, home=HOUSEHOLD):
    return list((await db.execute(select(RecommendationRow).where(RecommendationRow.household_id == home))).scalars())


# ----------------------------------------------------------------------------- one home


async def test_a_plus_home_gets_at_most_three_ranked_items_including_optimizer_advice(db_session):
    user = await make_user(db_session)

    result = await runner_for(await make_gateway()).run(db_session, target(user))

    rows = sorted(await rows_of(db_session), key=lambda r: r.rank)
    assert result == RunResult("generated", len(rows)) and 1 <= len(rows) <= 3
    assert [r.rank for r in rows] == list(range(1, len(rows) + 1))
    assert OPTIMIZER_VALUES & {r.kind for r in rows}
    optimizer_row = next(r for r in rows if r.kind in OPTIMIZER_VALUES)
    assert optimizer_row.unverified is True, "the shipped tariff tables are illustrative"
    assert (await db_session.execute(select(RecommenderRun.outcome))).scalar_one() == "generated"


async def test_a_free_home_never_gets_optimizer_advice_and_the_optimizer_is_not_even_run(db_session, monkeypatch):
    ran: list[str] = []
    real = signals_module.OptimizerAgent

    class Spy(real):
        async def run(self, call, *, config=None):
            ran.append("optimizer")
            return await super().run(call, config=config)

    monkeypatch.setattr(signals_module, "OptimizerAgent", Spy)
    user = await make_user(db_session, tier="free")

    result = await runner_for(await make_gateway(), PLAN_TIERS_ENABLED=True).run(db_session, target(user, Tier.FREE))

    rows = await rows_of(db_session)
    assert result.outcome == "generated" and rows, "forecast and history advice still reach a free home"
    assert not {r.kind for r in rows} & OPTIMIZER_VALUES
    assert ran == [], "no compute is spent on an agent the home may not receive"


async def test_the_plan_rule_comes_from_settings_so_a_deployment_can_open_the_optimizer_to_everyone(db_session):
    user = await make_user(db_session, tier="free")
    runner = runner_for(await make_gateway(), AI_PLUS_ONLY_AGENTS="")

    await runner.run(db_session, target(user, Tier.FREE))

    assert OPTIMIZER_VALUES & {r.kind for r in await rows_of(db_session)}


async def test_running_again_the_same_local_day_does_nothing_and_does_not_call_the_model_again(db_session):
    user = await make_user(db_session)
    narrator = CountingNarrator()
    runner = runner_for(await make_gateway(), narrator=narrator)
    await runner.run(db_session, target(user))
    first = {(r.id, r.body) for r in await rows_of(db_session)}

    again = await runner.run(db_session, target(user))

    assert again == RunResult("skipped") and narrator.calls == 1
    assert {(r.id, r.body) for r in await rows_of(db_session)} == first


async def test_the_local_day_decides_the_run_not_the_utc_day(db_session):
    user = await make_user(db_session)
    gateway = await make_gateway()
    late_evening = datetime(2026, 11, 14, 17, 30, tzinfo=timezone.utc)  # 23:00 IST, still the 14th
    after_midnight = datetime(2026, 11, 14, 19, 0, tzinfo=timezone.utc)  # 00:30 IST on the 15th, UTC still the 14th

    await runner_for(gateway, clock=lambda: late_evening).run(db_session, target(user))
    next_local_day = await runner_for(gateway, clock=lambda: after_midnight).run(db_session, target(user))

    keys = {r.run_key for r in (await db_session.execute(select(RecommenderRun))).scalars()}
    assert keys == {"2026-11-14", "2026-11-15"} and next_local_day.outcome in {"generated", "empty"}


async def test_the_same_advice_is_not_issued_again_the_next_day_but_returns_after_the_window(db_session):
    user = await make_user(db_session)
    gateway = await make_gateway()
    await runner_for(gateway).run(db_session, target(user))
    first_keys = {r.dedupe_key for r in await rows_of(db_session)}

    tomorrow = NOW + timedelta(days=1)
    result = await runner_for(gateway, clock=lambda: tomorrow).run(db_session, target(user))
    reissued = {r.dedupe_key for r in await rows_of(db_session) if r.run_key == "2026-11-15"} & first_keys
    assert reissued == set(), "the same advice is not issued twice inside the dedupe window"
    assert result.outcome in {"generated", "empty"}

    much_later = NOW + timedelta(days=8)
    await runner_for(gateway, clock=lambda: much_later).run(db_session, target(user))
    assert {r.dedupe_key for r in await rows_of(db_session) if r.run_key == "2026-11-22"} & first_keys, "after the window it may return"


async def test_an_event_run_is_separate_from_the_daily_run_and_happens_once(db_session):
    user = await make_user(db_session)
    runner = runner_for(await make_gateway(), AI_RECOMMENDER_DEDUPE_DAYS=0)
    await runner.run(db_session, target(user))

    first = await runner.run(db_session, target(user), event=True)
    second = await runner.run(db_session, target(user), event=True)

    assert first.outcome == "generated" and second == RunResult("skipped")
    assert {r.run_key for r in (await db_session.execute(select(RecommenderRun))).scalars()} == {"2026-11-14", "2026-11-14:event"}


async def test_a_home_with_no_data_gets_a_marker_and_no_recommendations(db_session):
    user = await make_user(db_session)

    result = await runner_for(await make_gateway(records=False)).run(db_session, target(user))

    assert result == RunResult("no_data") and await rows_of(db_session) == []
    assert (await db_session.execute(select(RecommenderRun.outcome))).scalar_one() == "no_data"


async def test_a_source_that_fails_does_not_cost_the_home_its_other_advice(db_session, monkeypatch):
    class Broken:
        def __init__(self, *a, **k): ...

        async def run(self, call, *, config=None):
            raise RuntimeError("optimizer exploded")

    monkeypatch.setattr(signals_module, "OptimizerAgent", Broken)
    user = await make_user(db_session)

    result = await runner_for(await make_gateway()).run(db_session, target(user))

    rows = await rows_of(db_session)
    assert result.outcome == "generated" and rows and not {r.kind for r in rows} & OPTIMIZER_VALUES


async def test_an_unknown_home_is_skipped_without_a_marker(db_session):
    user = await make_user(db_session)

    async def nobody(db, t):
        return None

    runner = RecommenderRunner(energy=None, narrator=DeterministicNarrator(), settings=config(), clock=lambda: NOW, gateway_factory=nobody)

    assert await runner.run(db_session, target(user)) == RunResult("skipped")
    assert (await db_session.execute(select(func.count()).select_from(RecommenderRun))).scalar_one() == 0


async def test_losing_the_race_to_another_worker_is_a_skip_not_an_error(db_session, monkeypatch):
    async def lost(self, *a, **k):
        raise RunAlreadyRecordedError("2026-11-14")

    monkeypatch.setattr(RecommendationService, "record_run", lost)
    user = await make_user(db_session)

    assert await runner_for(await make_gateway()).run(db_session, target(user)) == RunResult("skipped")


async def test_polished_wording_is_stored_only_when_grounded_with_one_call_per_home(db_session):
    user = await make_user(db_session)
    gateway = await make_gateway()
    probe = runner_for(gateway, AI_RECOMMENDER_DEDUPE_DAYS=0)
    await probe.run(db_session, target(user), event=True)  # learn the keys and texts this home produces
    produced = sorted(await rows_of(db_session), key=lambda r: r.rank)
    await db_session.execute(RecommendationRow.__table__.delete())
    await db_session.execute(RecommenderRun.__table__.delete())

    good, bad = produced[0], produced[1]
    llm = FakePolisher({good.dedupe_key: "Heads up. " + good.body, bad.dedupe_key: bad.body + " Save 777 INR."})
    result = await runner_for(gateway, narrator=LlmNarrator(llm), AI_RECOMMENDER_DEDUPE_DAYS=0).run(db_session, target(user))

    assert result.outcome == "generated" and len(llm.calls) == 1, "one structured call for all of the home's items"
    stored = {r.dedupe_key: r for r in await rows_of(db_session)}
    assert stored[bad.dedupe_key].body == bad.body and stored[bad.dedupe_key].narration == "deterministic"
    assert stored[good.dedupe_key].narration == "llm" and stored[good.dedupe_key].body == "Heads up. " + good.body


# ----------------------------------------------------------------------------- the worker


async def homes(client, db_session, n: int, *, prefix="rw") -> list[str]:
    """`n` completed homes with ids sorted ascending. Created directly: logging in n users would trip the login rate limit."""
    ids = []
    for i in range(n):
        user = await make_user(db_session)
        home = f"home_{prefix}{i:02d}"
        db_session.add(SolarSystem(
            user_id=user.id, household_id=home, is_primary=True, panel_type="Monocrystalline", panel_qty=10, system_type="Hybrid",
            inverter_brand="Growatt", inverter_capacity_kw=5, is_complete=True,
        ))
        ids.append(home)
    await db_session.flush()
    return sorted(ids)


def session_scope_for(db):
    @asynccontextmanager
    async def scope():
        yield db
        await db.flush()

    return scope


def worker_for(db, runner_factory, *, stop=None, **cfg) -> RecommenderWorker:
    return RecommenderWorker(runner_factory, config(**cfg), session=session_scope_for(db), clock=lambda: NOW, stop=stop)


class StubRunner:
    def __init__(self, behaviour=None, delay=0.0):
        self.seen: list[tuple[str, bool]] = []
        self.behaviour, self.delay = behaviour or {}, delay
        self.running = self.peak = 0

    async def run(self, db, target, *, event=False):
        self.running += 1
        self.peak = max(self.peak, self.running)
        try:
            self.seen.append((target.household_id, event))
            if self.delay:
                await asyncio.sleep(self.delay)
            action = self.behaviour.get(target.household_id)
            if isinstance(action, Exception):
                raise action
            if action == "hang":
                await asyncio.sleep(5)
            return RunResult("generated", 1)
        finally:
            self.running -= 1


async def test_the_worker_takes_homes_without_todays_marker_in_a_stable_order_up_to_the_batch_size(client, db_session):
    ids = await homes(client, db_session, 4)
    worker = worker_for(db_session, StubRunner, AI_RECOMMENDER_BATCH_SIZE=3)
    db_session.add(RecommenderRun(user_id=(await db_session.execute(select(User.id))).scalars().first(), household_id=ids[0], run_key="2026-11-14", outcome="generated"))
    await db_session.flush()

    picked = await worker.select(NOW)

    assert [t.household_id for t, _ in picked] == ids[1:4] and not any(event for _, event in picked)


async def test_one_failing_or_hanging_home_never_stops_the_pass(client, db_session):
    ids = await homes(client, db_session, 4)
    stub = StubRunner({ids[1]: RuntimeError("boom"), ids[2]: "hang"})
    worker = worker_for(db_session, lambda: stub, AI_RECOMMENDER_HOUSEHOLD_TIMEOUT_SECONDS=0.2, AI_RECOMMENDER_CONCURRENCY=4)

    summary, selected = await worker.run_pass()

    assert selected == 4 and sorted(h for h, _ in stub.seen) == ids
    assert summary.outcomes["generated"] == 2 and summary.outcomes["error"] == 1 and summary.outcomes["timeout"] == 1


async def test_a_pass_never_works_on_more_homes_at_once_than_the_concurrency_setting(client, db_session):
    await homes(client, db_session, 6)
    stub = StubRunner(delay=0.02)

    await worker_for(db_session, lambda: stub, AI_RECOMMENDER_CONCURRENCY=2).run_pass()

    assert len(stub.seen) == 6 and stub.peak == 2


async def test_running_the_worker_twice_in_a_day_does_not_duplicate_a_homes_recommendations(client, db_session):
    ids = await homes(client, db_session, 2)
    gateway = await make_gateway()
    worker = worker_for(db_session, lambda: runner_for(gateway), AI_RECOMMENDER_CONCURRENCY=1)

    first, selected_first = await worker.run_pass()
    snapshot = {(r.household_id, r.dedupe_key) for r in (await db_session.execute(select(RecommendationRow))).scalars()}
    second, selected_second = await worker.run_pass()

    assert selected_first == 2 and first.outcomes["generated"] == 2
    assert selected_second == 0 and second.total == 0, "every home already has today's marker, so none is even selected"
    assert {(r.household_id, r.dedupe_key) for r in (await db_session.execute(select(RecommendationRow))).scalars()} == snapshot
    assert (await db_session.execute(select(func.count()).select_from(RecommenderRun))).scalar_one() == len(ids)


async def test_a_batch_that_is_too_small_for_the_fleet_is_continued_by_the_next_pass(client, db_session):
    await homes(client, db_session, 3)
    stub = StubRunner()

    class Marking(StubRunner):
        async def run(self, db, target, *, event=False):
            db.add(RecommenderRun(user_id=target.user_id, household_id=target.household_id, run_key="2026-11-14", outcome="generated"))
            await db.flush()
            return await super().run(db, target, event=event)

    stub = Marking()
    worker = worker_for(db_session, lambda: stub, AI_RECOMMENDER_BATCH_SIZE=2, AI_RECOMMENDER_CONCURRENCY=1)

    _, first = await worker.run_pass()
    _, second = await worker.run_pass()
    _, third = await worker.run_pass()

    assert (first, second, third) == (2, 1, 0) and len({h for h, _ in stub.seen}) == 3


async def test_a_fresh_major_event_triggers_one_extra_run_that_goes_first(client, db_session):
    ids = await homes(client, db_session, 3)
    system_owner = (await db_session.execute(select(User.id))).scalars().first()
    for kind, home, age in (("grid_outage", ids[2], 600), ("low_battery", ids[1], 3 * 3600), ("battery_full", ids[0], 60)):
        db_session.add(HomeNotification(user_id=system_owner, household_id=home, kind=kind, title="t", body="b", created_at=NOW - timedelta(seconds=age)))
    await db_session.flush()

    picked = await worker_for(db_session, StubRunner).select(NOW)

    events = [(t.household_id, e) for t, e in picked if e]
    assert events == [(ids[2], True)], "only a recent notification of a major kind counts: not an old one, not a minor kind"
    assert picked[0][1] is True and sorted(t.household_id for t, e in picked if not e) == ids

    off = await worker_for(db_session, StubRunner, AI_RECOMMENDER_EVENT_RUNS_ENABLED=False).select(NOW)
    assert not any(e for _, e in off)


async def test_the_retention_sweep_runs_once_a_day_and_survives_its_own_failure(client, db_session, monkeypatch):
    await homes(client, db_session, 1)
    calls: list[int] = []

    async def purge(self, days):
        calls.append(days)
        return (0, 0)

    monkeypatch.setattr(RecommendationService, "purge", purge)
    worker = worker_for(db_session, StubRunner, AI_RECOMMENDER_RETENTION_DAYS=45)
    await worker.run_pass()
    await worker.run_pass()
    assert calls == [45], "once per local day"

    async def broken(self, days):
        raise RuntimeError("db hiccup")

    monkeypatch.setattr(RecommendationService, "purge", broken)
    other = worker_for(db_session, StubRunner)
    await other.run_pass()  # must not raise


async def test_serve_stops_cleanly_when_told_to_and_drains_a_full_batch_without_waiting(client, db_session):
    await homes(client, db_session, 3)
    stop = asyncio.Event()

    class Marking(StubRunner):
        async def run(self, db, target, *, event=False):
            db.add(RecommenderRun(user_id=target.user_id, household_id=target.household_id, run_key="2026-11-14", outcome="generated"))
            await db.flush()
            return await super().run(db, target, event=event)

    stub = Marking()
    worker = worker_for(db_session, lambda: stub, stop=stop, AI_RECOMMENDER_BATCH_SIZE=2, AI_RECOMMENDER_INTERVAL_SECONDS=3600, AI_RECOMMENDER_CONCURRENCY=1)
    serving = asyncio.create_task(worker.serve())
    for _ in range(100):
        await asyncio.sleep(0.02)
        if len({h for h, _ in stub.seen}) == 3:
            break
    assert len({h for h, _ in stub.seen}) == 3, "the second pass started without waiting for the hour-long interval"

    stop.set()
    await asyncio.wait_for(serving, timeout=2)


async def test_sigterm_lets_the_homes_in_flight_finish_and_skips_the_rest(client, db_session):
    await homes(client, db_session, 4)
    stop = asyncio.Event()
    finished: list[str] = []

    class Slow(StubRunner):
        async def run(self, db, target, *, event=False):
            await asyncio.sleep(0.1)
            finished.append(target.household_id)
            stop.set()  # SIGTERM arrives while the first homes are being worked on
            return RunResult("generated", 1)

    worker = worker_for(db_session, Slow, stop=stop, AI_RECOMMENDER_CONCURRENCY=2)

    summary, _ = await worker.run_pass()

    assert summary.outcomes["generated"] == 2 and summary.outcomes["stopped"] == 2 and len(finished) == 2


def test_the_runner_module_exposes_the_job_name_used_for_metrics():
    assert runner_module.JOB == "recommender" and NarrationItem is not None
