"""Recommendation storage: scoping, the status rules, run markers, retention, erasure. In-memory SQLite, no model."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from app.agents_platform.ambient.common import HouseholdTarget
from app.agents_platform.ambient.narration import NarratedText, NarrationSource
from app.agents_platform.ambient.recommender.engine import recommend
from app.agents_platform.ambient.recommender.models import OPTIMIZER_KINDS, Status
from app.agents_platform.ambient.recommender.service import (
    RecommendationNotFoundError,
    RecommendationService,
    RecommendationStateError,
    RunAlreadyRecordedError,
)
from app.agents_platform.ambient.recommender.tables import RecommendationRow, RecommenderRun
from app.agents_platform.budgets.tiers import Tier
from app.models.user import User
from tests.test_recommender_engine import inputs

HOME, OTHER_HOME = "home_aaa", "home_bbb"
CLOCK_NOW = datetime(2026, 11, 14, 16, 30, tzinfo=timezone.utc)


async def make_user(db) -> User:
    user = User(email=f"{uuid.uuid4().hex}@example.com", name="T", hashed_password=None)
    db.add(user)
    await db.flush()
    return user


def svc(db, now=CLOCK_NOW) -> RecommendationService:
    return RecommendationService(db, clock=lambda: now)


def target(user, home=HOME) -> HouseholdTarget:
    return HouseholdTarget(user_id=user.id, household_id=home, tier=Tier.PLUS)


def ranked(**kw):
    return list(recommend(inputs(**kw)).items)


async def store(db, user, *, home=HOME, run_key="2026-11-14", items=None, now=CLOCK_NOW):
    items = ranked() if items is None else items
    await svc(db, now).record_run(target(user, home), run_key, items, {}, outcome="generated")
    return (await db.execute(select(RecommendationRow).where(RecommendationRow.household_id == home, RecommendationRow.run_key == run_key))).scalars().all()


async def test_a_run_stores_its_items_and_its_marker_together(db_session):
    user = await make_user(db_session)
    rows = await store(db_session, user)

    assert len(rows) == 3 and sorted(r.rank for r in rows) == [1, 2, 3]
    assert all(r.status == "new" and r.narration == "deterministic" for r in rows)
    first = min(rows, key=lambda r: r.rank)
    assert first.kind == "shift_appliance" and first.unverified is True and "12 INR" in first.body
    assert await svc(db_session).has_run(HOME, "2026-11-14") and not await svc(db_session).has_run(HOME, "2026-11-15")
    assert await svc(db_session).has_run(HOME, "2026-11-14:event") is False


async def test_the_polished_wording_and_its_source_are_stored_when_given(db_session):
    user = await make_user(db_session)
    items = ranked()
    key = items[0].candidate.dedupe_key
    polished = {key: NarratedText(key, "A friendlier line about 12 INR.", NarrationSource.LLM)}

    await svc(db_session).record_run(target(user), "2026-11-14", items, polished, outcome="generated")

    rows = {r.dedupe_key: r for r in (await db_session.execute(select(RecommendationRow))).scalars()}
    assert rows[key].body == "A friendlier line about 12 INR." and rows[key].narration == "llm"
    assert all(r.narration == "deterministic" for k, r in rows.items() if k != key)


async def test_storing_the_same_run_twice_keeps_the_first_and_says_so(db_session):
    user = await make_user(db_session)
    await store(db_session, user)

    with pytest.raises(RunAlreadyRecordedError):
        await svc(db_session).record_run(target(user), "2026-11-14", ranked(), {}, outcome="generated")

    count = (await db_session.execute(select(func.count()).select_from(RecommendationRow))).scalar_one()
    assert count == 3, "the failed second attempt left nothing behind"
    runs = (await db_session.execute(select(func.count()).select_from(RecommenderRun))).scalar_one()
    assert runs == 1


async def test_an_empty_run_still_leaves_a_marker(db_session):
    user = await make_user(db_session)
    await svc(db_session).record_run(target(user), "2026-11-14", [], {}, outcome="no_data")
    assert await svc(db_session).has_run(HOME, "2026-11-14")
    assert (await db_session.execute(select(RecommenderRun.outcome))).scalar_one() == "no_data"


async def test_list_shows_new_and_seen_unexpired_items_newest_run_first_then_rank(db_session):
    user = await make_user(db_session)
    old = await store(db_session, user, run_key="2026-11-13", now=CLOCK_NOW - timedelta(days=1))
    for row in old:
        row.created_at = CLOCK_NOW - timedelta(days=1)
        row.valid_until = CLOCK_NOW + timedelta(hours=5)
    new = await store(db_session, user)
    for row in new:
        row.created_at = CLOCK_NOW
        row.valid_until = CLOCK_NOW + timedelta(hours=20)
    await db_session.flush()

    listed = await svc(db_session).list(user.id, HOME)

    assert [r.run_key for r in listed] == ["2026-11-14"] * 3 + ["2026-11-13"] * 3
    assert [r.rank for r in listed[:3]] == [1, 2, 3]


async def test_list_hides_dismissed_acted_and_expired_unless_asked(db_session):
    user = await make_user(db_session)
    rows = sorted(await store(db_session, user), key=lambda r: r.rank)
    for row in rows:
        row.valid_until = CLOCK_NOW + timedelta(hours=3)
    await svc(db_session).dismiss(user.id, HOME, rows[0].id)
    await svc(db_session).mark_acted(user.id, HOME, rows[1].id)
    rows[2].valid_until = CLOCK_NOW - timedelta(minutes=1)
    await db_session.flush()

    assert await svc(db_session).list(user.id, HOME) == []
    assert [r.id for r in await svc(db_session).list(user.id, HOME, include_expired=True)] == [rows[2].id]
    assert [r.id for r in await svc(db_session).list(user.id, HOME, status=Status.DISMISSED)] == [rows[0].id]
    assert [r.id for r in await svc(db_session).list(user.id, HOME, status=Status.ACTED)] == [rows[1].id]


async def test_another_users_or_another_homes_recommendation_is_not_found(db_session):
    owner, stranger = await make_user(db_session), await make_user(db_session)
    (row, *_) = await store(db_session, owner)

    for call in (svc(db_session).get, svc(db_session).mark_seen, svc(db_session).dismiss, svc(db_session).mark_acted):
        with pytest.raises(RecommendationNotFoundError):
            await call(stranger.id, HOME, row.id)  # another user
        with pytest.raises(RecommendationNotFoundError):
            await call(owner.id, OTHER_HOME, row.id)  # the owner's other home
    assert await svc(db_session).list(stranger.id, HOME) == []
    assert (await svc(db_session).get(owner.id, HOME, row.id)).id == row.id


async def test_an_unknown_id_is_not_found(db_session):
    user = await make_user(db_session)
    with pytest.raises(RecommendationNotFoundError):
        await svc(db_session).get(user.id, HOME, uuid.uuid4())


async def test_status_moves_forward_and_repeating_a_step_is_harmless(db_session):
    user = await make_user(db_session)
    (row, *_) = await store(db_session, user)

    seen = await svc(db_session).mark_seen(user.id, HOME, row.id)
    first_seen_at = seen.seen_at
    again = await svc(db_session, CLOCK_NOW + timedelta(hours=1)).mark_seen(user.id, HOME, row.id)
    assert again.status == "seen" and again.seen_at == first_seen_at, "a retry does not move the timestamp"

    dismissed = await svc(db_session).dismiss(user.id, HOME, row.id)
    assert dismissed.status == "dismissed" and dismissed.dismissed_at is not None
    assert (await svc(db_session).mark_seen(user.id, HOME, row.id)).status == "dismissed", "seeing a dismissed item never revives it"
    assert (await svc(db_session).dismiss(user.id, HOME, row.id)).status == "dismissed"


async def test_dismissing_something_the_user_acted_on_is_a_conflict(db_session):
    user = await make_user(db_session)
    (row, *_) = await store(db_session, user)
    await svc(db_session).mark_acted(user.id, HOME, row.id)

    with pytest.raises(RecommendationStateError):
        await svc(db_session).dismiss(user.id, HOME, row.id)
    assert (await svc(db_session).get(user.id, HOME, row.id)).status == "acted"


async def test_optimizer_items_are_hidden_from_a_user_whose_plan_does_not_allow_them(db_session):
    user = await make_user(db_session)
    rows = await store(db_session, user)
    optimizer_row = next(r for r in rows if r.kind in {k.value for k in OPTIMIZER_KINDS})
    other_row = next(r for r in rows if r.kind not in {k.value for k in OPTIMIZER_KINDS})
    for r in rows:
        r.valid_until = CLOCK_NOW + timedelta(hours=3)

    listed = await svc(db_session).list(user.id, HOME, allow_optimizer=False)

    assert optimizer_row.id not in {r.id for r in listed} and other_row.id in {r.id for r in listed}
    for action in (svc(db_session).get, svc(db_session).mark_seen, svc(db_session).dismiss):
        with pytest.raises(RecommendationNotFoundError):
            await action(user.id, HOME, optimizer_row.id, allow_optimizer=False)
    assert optimizer_row.id in {r.id for r in await svc(db_session).list(user.id, HOME, allow_optimizer=True)}


async def test_recent_keys_cover_everything_issued_in_the_window_whatever_became_of_it(db_session):
    user = await make_user(db_session)
    rows = await store(db_session, user)
    rows[0].status = "dismissed"
    rows[1].created_at = CLOCK_NOW - timedelta(days=9)
    await db_session.flush()

    keys = await svc(db_session).recent_keys(HOME, days=7)

    assert keys == {r.dedupe_key for r in rows if r is not rows[1]}
    assert await svc(db_session).recent_keys(OTHER_HOME, days=7) == frozenset()
    assert await svc(db_session).recent_keys(HOME, days=0) == frozenset()


async def test_retention_removes_old_recommendations_and_markers_only(db_session):
    user = await make_user(db_session)
    old = await store(db_session, user, run_key="2026-08-01")
    keep = await store(db_session, user, run_key="2026-11-14")
    for r in old:
        r.created_at = CLOCK_NOW - timedelta(days=120)
    run = (await db_session.execute(select(RecommenderRun).where(RecommenderRun.run_key == "2026-08-01"))).scalar_one()
    run.created_at = CLOCK_NOW - timedelta(days=120)
    await db_session.flush()

    removed = await svc(db_session).purge(90)

    assert removed == (3, 1)
    left = (await db_session.execute(select(RecommendationRow.id))).scalars().all()
    assert set(left) == {r.id for r in keep}


async def test_erasing_a_user_removes_their_recommendations_and_markers_not_anyone_elses(db_session):
    a, b = await make_user(db_session), await make_user(db_session)
    await store(db_session, a)
    await store(db_session, b, home=OTHER_HOME)

    assert await svc(db_session).erase_user(a.id) == 3

    assert (await db_session.execute(select(func.count()).select_from(RecommendationRow))).scalar_one() == 3
    assert not await svc(db_session).has_run(HOME, "2026-11-14") and await svc(db_session).has_run(OTHER_HOME, "2026-11-14")
