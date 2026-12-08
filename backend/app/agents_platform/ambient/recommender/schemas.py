"""API shapes of the Recommender."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

from pydantic import BaseModel

from app.agents_platform.ambient.recommender.tables import RecommendationRow


def as_utc(value: datetime) -> datetime:
    """SQLite hands back naive datetimes; every stored value is UTC."""
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


class ImpactOut(BaseModel):
    energy_kwh: float | None = None
    savings_inr: float | None = None
    unverified: bool = False
    basis: str = ""


class RecommendationOut(BaseModel):
    id: uuid.UUID
    household_id: str
    kind: str
    rank: int
    title: str
    body: str
    impact: ImpactOut
    unverified: bool  # a rupee figure rests on a tariff that is not an official tariff order
    source: str
    narration: str  # deterministic | llm
    status: str
    valid_from: datetime
    valid_until: datetime
    expired: bool
    created_at: datetime
    seen_at: datetime | None = None
    dismissed_at: datetime | None = None
    acted_at: datetime | None = None
    snooze_until: datetime | None = None  # hidden from the open list until then ("Remind me later")

    @classmethod
    def from_row(cls, row: RecommendationRow, now: datetime) -> RecommendationOut:
        def opt(value: datetime | None) -> datetime | None:
            return None if value is None else as_utc(value)

        return cls(
            id=row.id,
            household_id=row.household_id,
            kind=row.kind,
            rank=row.rank,
            title=row.title,
            body=row.body,
            impact=ImpactOut.model_validate(json.loads(row.impact_json or "{}")),
            unverified=row.unverified,
            source=row.source,
            narration=row.narration,
            status=row.status,
            valid_from=as_utc(row.valid_from),
            valid_until=as_utc(row.valid_until),
            expired=as_utc(row.valid_until) <= now,
            created_at=as_utc(row.created_at),
            seen_at=opt(row.seen_at),
            dismissed_at=opt(row.dismissed_at),
            acted_at=opt(row.acted_at),
            snooze_until=opt(row.snooze_until),
        )


class RecommendationListOut(BaseModel):
    household_id: str
    items: list[RecommendationOut]
    count: int


class RecommendationHistoryOut(BaseModel):
    """What the user acted on or dismissed in the last `days` days (expired or not), and how many they acted on."""

    household_id: str
    days: int
    items: list[RecommendationOut]
    count: int
    acted_count: int
