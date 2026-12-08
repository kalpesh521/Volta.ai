"""
Reports: storage, scoped reads, retention.

* Reads are scoped to the owner and the home; an unknown, foreign or other-home id is a 404, never a 403.
* A report is stored once per home and period. Running again for a stored period is a no-op; to regenerate one, delete
  its row (there is no API for that by design: a report is a record, not a draft).
"""
from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents_platform.ambient.common import HouseholdTarget, utcnow
from app.agents_platform.ambient.reporter.models import ReportBody
from app.agents_platform.ambient.reporter.periods import Period
from app.agents_platform.ambient.reporter.repository import ReportRepository
from app.agents_platform.ambient.reporter.tables import ReportRow
from app.core.exceptions import AppError


class ReportNotFoundError(AppError):
    status_code = 404
    code = "report_not_found"

    def __init__(self) -> None:
        super().__init__("Report not found.")


class ReportAlreadyExistsError(Exception):
    """Another run stored this home's report for this period first."""


class ReportService:
    def __init__(self, db: AsyncSession, *, clock=utcnow) -> None:
        self._db = db
        self._repo = ReportRepository(db)
        self._clock = clock

    async def list(self, user_id: uuid.UUID, household_id: str, *, kind: str | None = None, limit: int = 20) -> list[ReportRow]:
        return await self._repo.list(user_id, household_id, kind=kind, limit=limit)

    async def get(self, user_id: uuid.UUID, household_id: str, report_id: uuid.UUID) -> ReportRow:
        row = await self._repo.get(user_id, household_id, report_id)
        if row is None:
            raise ReportNotFoundError()
        return row

    async def exists(self, household_id: str, period: Period) -> bool:
        return await self._repo.exists(household_id, period.kind.value, period.start)

    async def banked_units_after(self, household_id: str, period: Period) -> float:
        """The banked units the stored report for `period` carried out (0 when there is none or it banked nothing)."""
        row = await self._repo.find(household_id, period.kind.value, period.start)
        if row is None:
            return 0.0
        bill = ReportBody.model_validate_json(row.body_json).bill
        return bill.banked_units_out_kwh if bill is not None else 0.0

    async def store(self, target: HouseholdTarget, period: Period, body: ReportBody, *, html: str, text: str) -> ReportRow:
        row = ReportRow(
            user_id=target.user_id,
            household_id=target.household_id,
            period_kind=period.kind.value,
            period_key=period.key,
            period_start=period.start,
            period_end=period.end,
            timezone=body.timezone,
            body_json=body.model_dump_json(),
            html=html,
            plain_text=text,
            narration=body.narration,
            unverified=body.unverified,
            created_at=self._clock(),
        )
        try:
            async with self._db.begin_nested():
                await self._repo.add(row)
        except IntegrityError as exc:
            raise ReportAlreadyExistsError(period.key) from exc
        return row

    async def purge(self, retention_days: int) -> int:
        return await self._repo.purge_before(self._clock() - timedelta(days=retention_days))

    async def erase_user(self, user_id: uuid.UUID) -> int:
        return await self._repo.delete_for_user(user_id)
