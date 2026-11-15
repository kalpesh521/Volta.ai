"""
The ambient stores against a real Postgres (opt-in): two workers racing on one home and day produce exactly one run, and
the savepoint around the insert leaves the winner's transaction usable.

    TEST_POSTGRES_URL=postgresql+asyncpg://volta:volta@localhost:5434/<scratch db> pytest tests/test_ambient_postgres.py

The database must be migrated to head. These tests commit and delete what they inserted: use a scratch database.
"""
from __future__ import annotations

import asyncio
import os
import uuid
from datetime import date, datetime, timezone

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.agents_platform.ambient.common import HouseholdTarget
from app.agents_platform.ambient.recommender.engine import recommend
from app.agents_platform.ambient.recommender.service import RecommendationService, RunAlreadyRecordedError
from app.agents_platform.ambient.recommender.tables import RecommendationRow, RecommenderRun
from app.agents_platform.ambient.reporter.periods import PeriodKind, last_complete_period
from app.agents_platform.ambient.reporter.render import render_html, render_text
from app.agents_platform.ambient.reporter.service import ReportAlreadyExistsError, ReportService
from app.agents_platform.ambient.reporter.tables import ReportRow
from app.agents_platform.budgets.tiers import Tier
from tests.test_recommender_engine import inputs
from tests.test_reporter_service_api import sample_body

POSTGRES_URL = os.environ.get("TEST_POSTGRES_URL", "")
pytestmark = pytest.mark.skipif(not POSTGRES_URL, reason="TEST_POSTGRES_URL is not set")
NOW = datetime(2026, 11, 14, 17, 30, tzinfo=timezone.utc)


async def test_two_workers_storing_the_same_run_leave_exactly_one_run():
    engine = create_async_engine(POSTGRES_URL)
    home, user_id = f"amb-{uuid.uuid4().hex[:8]}", uuid.uuid4()
    target = HouseholdTarget(user_id, home, Tier.PLUS)
    items = list(recommend(inputs(now=NOW)).items)

    async def worker() -> str:
        async with AsyncSession(engine, expire_on_commit=False) as db:
            try:
                await RecommendationService(db, clock=lambda: NOW).record_run(target, "2026-11-14", items, {}, outcome="generated")
                await db.commit()
                return "stored"
            except RunAlreadyRecordedError:
                await db.rollback()
                return "lost"

    try:
        outcomes = sorted(await asyncio.gather(worker(), worker(), worker()))
        assert outcomes == ["lost", "lost", "stored"]
        async with AsyncSession(engine) as check:
            assert (await check.execute(select(func.count()).select_from(RecommenderRun).where(RecommenderRun.household_id == home))).scalar_one() == 1
            assert (await check.execute(select(func.count()).select_from(RecommendationRow).where(RecommendationRow.household_id == home))).scalar_one() == len(items)
            row = (await check.execute(select(RecommendationRow).where(RecommendationRow.household_id == home))).scalars().first()
            assert row.valid_until.tzinfo is not None and row.unverified in (True, False)
    finally:
        async with AsyncSession(engine) as cleanup:
            await cleanup.execute(delete(RecommendationRow).where(RecommendationRow.household_id == home))
            await cleanup.execute(delete(RecommenderRun).where(RecommenderRun.household_id == home))
            await cleanup.commit()
        await engine.dispose()


async def test_a_report_is_stored_once_per_home_and_period_even_when_runs_race():
    engine = create_async_engine(POSTGRES_URL)
    home, user_id = f"amb-{uuid.uuid4().hex[:8]}", uuid.uuid4()
    target = HouseholdTarget(user_id, home, Tier.PLUS)
    period = last_complete_period(PeriodKind.WEEKLY, date(2026, 11, 16))
    body = sample_body(period)

    async def worker() -> str:
        async with AsyncSession(engine, expire_on_commit=False) as db:
            try:
                await ReportService(db, clock=lambda: NOW).store(target, period, body, html=render_html(body), text=render_text(body))
                await db.commit()
                return "stored"
            except ReportAlreadyExistsError:
                await db.rollback()
                return "lost"

    try:
        assert sorted(await asyncio.gather(worker(), worker())) == ["lost", "stored"]
        async with AsyncSession(engine) as check:
            stored = (await check.execute(select(ReportRow).where(ReportRow.household_id == home))).scalars().all()
            assert len(stored) == 1 and stored[0].period_key == "2026-W46" and stored[0].period_start == period.start
    finally:
        async with AsyncSession(engine) as cleanup:
            await cleanup.execute(delete(ReportRow).where(ReportRow.household_id == home))
            await cleanup.commit()
        await engine.dispose()
