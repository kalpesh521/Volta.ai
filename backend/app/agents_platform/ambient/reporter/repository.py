"""Scoped queries for `reports`. Every read takes the user id AND the household id, so a foreign id is just "not found"."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import and_, delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents_platform.ambient.reporter.tables import ReportRow


def _scope(user_id: uuid.UUID, household_id: str):
    return and_(ReportRow.user_id == user_id, ReportRow.household_id == household_id)


class ReportRepository:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def get(self, user_id: uuid.UUID, household_id: str, report_id: uuid.UUID) -> ReportRow | None:
        result = await self._db.execute(select(ReportRow).where(_scope(user_id, household_id), ReportRow.id == report_id))
        return result.scalar_one_or_none()

    async def list(self, user_id: uuid.UUID, household_id: str, *, kind: str | None, limit: int) -> list[ReportRow]:
        query = select(ReportRow).where(_scope(user_id, household_id))
        if kind:
            query = query.where(ReportRow.period_kind == kind)
        query = query.order_by(ReportRow.period_end.desc(), ReportRow.period_kind, ReportRow.id).limit(limit)
        return list((await self._db.execute(query)).scalars())

    async def find(self, household_id: str, kind: str, period_start: date) -> ReportRow | None:
        """The stored report of one home and period, for the runner (carrying a balance forward), never for a user read."""
        result = await self._db.execute(
            select(ReportRow).where(
                ReportRow.household_id == household_id, ReportRow.period_kind == kind, ReportRow.period_start == period_start
            )
        )
        return result.scalar_one_or_none()

    async def exists(self, household_id: str, kind: str, period_start: date) -> bool:
        result = await self._db.execute(
            select(ReportRow.id).where(
                ReportRow.household_id == household_id, ReportRow.period_kind == kind, ReportRow.period_start == period_start
            )
        )
        return result.first() is not None

    async def add(self, row: ReportRow) -> None:
        self._db.add(row)
        await self._db.flush()

    async def purge_before(self, cutoff: datetime) -> int:
        result = await self._db.execute(
            delete(ReportRow).where(ReportRow.created_at < cutoff).execution_options(synchronize_session=False)
        )
        return int(result.rowcount or 0)

    async def delete_for_user(self, user_id: uuid.UUID) -> int:
        result = await self._db.execute(
            delete(ReportRow).where(ReportRow.user_id == user_id).execution_options(synchronize_session=False)
        )
        return int(result.rowcount or 0)
