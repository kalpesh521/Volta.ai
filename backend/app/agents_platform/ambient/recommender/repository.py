"""
Scoped queries for `recommendations` and `recommender_runs`.

Every read of a user's recommendations takes the user id AND the household id in the WHERE clause. There is no query by
id alone, so an unknown id, another user's id and another home's id are all just "not found".
"""
from __future__ import annotations

import uuid
from collections.abc import Collection, Sequence
from datetime import datetime

from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents_platform.ambient.recommender.tables import RecommendationRow, RecommenderRun


def _scope(user_id: uuid.UUID, household_id: str):
    return and_(RecommendationRow.user_id == user_id, RecommendationRow.household_id == household_id)


class RecommendationRepository:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def get(self, user_id: uuid.UUID, household_id: str, rec_id: uuid.UUID) -> RecommendationRow | None:
        result = await self._db.execute(
            select(RecommendationRow).where(_scope(user_id, household_id), RecommendationRow.id == rec_id)
        )
        return result.scalar_one_or_none()

    async def list(
        self,
        user_id: uuid.UUID,
        household_id: str,
        *,
        statuses: Collection[str] | None,
        valid_at: datetime | None,
        exclude_kinds: Collection[str] = (),
        awake_at: datetime | None = None,
        created_since: datetime | None = None,
        limit: int,
    ) -> list[RecommendationRow]:
        """
        Newest run first, then rank. `valid_at` hides advice whose window has closed; None shows everything.
        `awake_at` hides advice snoozed past that moment; `created_since` keeps only advice issued since then.
        """
        query = select(RecommendationRow).where(_scope(user_id, household_id))
        if statuses:
            query = query.where(RecommendationRow.status.in_(list(statuses)))
        if valid_at is not None:
            query = query.where(RecommendationRow.valid_until > valid_at)
        if awake_at is not None:
            query = query.where(or_(RecommendationRow.snooze_until.is_(None), RecommendationRow.snooze_until <= awake_at))
        if created_since is not None:
            query = query.where(RecommendationRow.created_at >= created_since)
        if exclude_kinds:
            query = query.where(RecommendationRow.kind.not_in(list(exclude_kinds)))
        query = query.order_by(RecommendationRow.created_at.desc(), RecommendationRow.rank, RecommendationRow.id).limit(limit)
        return list((await self._db.execute(query)).scalars())

    async def count_acted_since(
        self, user_id: uuid.UUID, household_id: str, since: datetime, *, exclude_kinds: Collection[str] = ()
    ) -> int:
        """How many of this home's items the user acted on since `since` (by when they acted, not when it was issued)."""
        query = select(func.count()).select_from(RecommendationRow).where(
            _scope(user_id, household_id), RecommendationRow.status == "acted", RecommendationRow.acted_at >= since
        )
        if exclude_kinds:
            query = query.where(RecommendationRow.kind.not_in(list(exclude_kinds)))
        return int((await self._db.execute(query)).scalar_one())

    async def open_at(self, user_id: uuid.UUID, household_id: str, at: datetime) -> list[RecommendationRow]:
        """This home's `new` and `seen` advice whose validity window contains `at`: what an action can still fulfil."""
        query = (
            select(RecommendationRow)
            .where(
                _scope(user_id, household_id),
                RecommendationRow.status.in_(("new", "seen")),
                RecommendationRow.valid_from <= at,
                RecommendationRow.valid_until > at,
            )
            .order_by(RecommendationRow.created_at, RecommendationRow.rank, RecommendationRow.id)
        )
        return list((await self._db.execute(query)).scalars())

    async def recent_keys(self, household_id: str, since: datetime) -> frozenset[str]:
        """Dedupe keys issued to this home since `since`, whatever became of them."""
        result = await self._db.execute(
            select(RecommendationRow.dedupe_key).where(
                RecommendationRow.household_id == household_id, RecommendationRow.created_at >= since
            )
        )
        return frozenset(result.scalars())

    async def add_many(self, rows: Sequence[RecommendationRow]) -> None:
        self._db.add_all(list(rows))
        await self._db.flush()

    async def flush(self) -> None:
        await self._db.flush()

    # --- runs

    async def has_run(self, household_id: str, run_key: str) -> bool:
        result = await self._db.execute(
            select(RecommenderRun.id).where(RecommenderRun.household_id == household_id, RecommenderRun.run_key == run_key)
        )
        return result.first() is not None

    async def add_run(self, run: RecommenderRun) -> None:
        self._db.add(run)
        await self._db.flush()

    # --- retention and erasure

    async def purge_before(self, cutoff: datetime) -> tuple[int, int]:
        """Delete recommendations and run markers created before `cutoff`. Returns (recommendations, runs)."""
        recs = await self._db.execute(
            delete(RecommendationRow).where(RecommendationRow.created_at < cutoff).execution_options(synchronize_session=False)
        )
        runs = await self._db.execute(
            delete(RecommenderRun).where(RecommenderRun.created_at < cutoff).execution_options(synchronize_session=False)
        )
        return int(recs.rowcount or 0), int(runs.rowcount or 0)

    async def delete_for_user(self, user_id: uuid.UUID) -> int:
        recs = await self._db.execute(
            delete(RecommendationRow).where(RecommendationRow.user_id == user_id).execution_options(synchronize_session=False)
        )
        await self._db.execute(
            delete(RecommenderRun).where(RecommenderRun.user_id == user_id).execution_options(synchronize_session=False)
        )
        return int(recs.rowcount or 0)
