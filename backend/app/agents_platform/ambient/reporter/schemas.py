"""API shapes of the Reporter."""
from __future__ import annotations

import json
import uuid
from datetime import date, datetime

from pydantic import BaseModel

from app.agents_platform.ambient.recommender.schemas import as_utc
from app.agents_platform.ambient.reporter.models import ReportBody
from app.agents_platform.ambient.reporter.tables import ReportRow


class ReportSummaryOut(BaseModel):
    id: uuid.UUID
    household_id: str
    kind: str
    period_key: str
    label: str
    period_start: date
    period_end: date
    unverified: bool
    narration: str
    created_at: datetime
    generation_kwh: float
    consumption_kwh: float
    import_kwh: float
    export_kwh: float
    self_consumption_percent: float | None
    days_with_data: int  # the report's real state: complete when it equals `days_expected`
    days_expected: int

    @classmethod
    def from_row(cls, row: ReportRow) -> ReportSummaryOut:
        body = ReportBody.model_validate_json(row.body_json)
        return cls(
            id=row.id,
            household_id=row.household_id,
            kind=row.period_kind,
            period_key=row.period_key,
            label=body.label,
            period_start=row.period_start,
            period_end=row.period_end,
            unverified=row.unverified,
            narration=row.narration,
            created_at=as_utc(row.created_at),
            generation_kwh=body.totals.generation_kwh,
            consumption_kwh=body.totals.consumption_kwh,
            import_kwh=body.totals.import_kwh,
            export_kwh=body.totals.export_kwh,
            self_consumption_percent=body.totals.self_consumption_percent,
            days_with_data=body.coverage.days_with_data,
            days_expected=body.coverage.days_expected,
        )


class ReportOut(ReportSummaryOut):
    body: dict

    @classmethod
    def from_row(cls, row: ReportRow) -> ReportOut:
        summary = ReportSummaryOut.from_row(row)
        return cls(**summary.model_dump(), body=json.loads(row.body_json))


class ReportListOut(BaseModel):
    household_id: str
    items: list[ReportSummaryOut]
    count: int
