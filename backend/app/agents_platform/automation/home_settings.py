"""
The per-home automation kill switch (`automation_home_settings`).

Pausing a home is one promise kept in four places, so it cannot be half-true:

* the rule executor evaluates none of the home's rules (`RuleExecutor`, checked again right before a firing acts);
* a new device-action proposal for the home is refused, and so is confirming one (`ActionService`);
* confirmations already waiting are cancelled here, at the moment of pausing;
* a command already queued for the home is blocked at delivery (`OutboxPublisher`) and at publish (`publish_node`).

Resuming clears the flag only: cancelled confirmations stay cancelled (the user asks again), rules carry on from their
stored state. The flag is per home, not per user, and only the home's owner can change it (the router checks ownership).
"""
from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents_platform.agents.device_action.models import ActionAuditEvent, ActionProposal
from app.agents_platform.automation.models import AutomationHomeSettings
from app.agents_platform.automation.schemas import AutomationSettingsOut
from app.core.exceptions import AppError

PAUSED_REASON = "automation_paused"
PAUSED_MESSAGE = "Automation is paused for this home, so devices cannot be switched. Resume it on the Automation page first."
# Statuses of a proposal that is still waiting for the user. `confirming` is an in-flight claim: it is left alone and is
# stopped at publish instead, so a pause never races a confirmation into a half-written row.
_WAITING = ("awaiting_confirmation",)


class HomeAutomationPausedError(AppError):
    status_code = 409
    code = PAUSED_REASON

    def __init__(self) -> None:
        super().__init__(PAUSED_MESSAGE)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


async def is_home_paused(db: AsyncSession, household_id: str) -> bool:
    """True when the home's owner has paused automation. A home without a settings row is running."""
    paused = await db.scalar(
        select(AutomationHomeSettings.paused).where(AutomationHomeSettings.household_id == household_id)
    )
    return bool(paused)


class AutomationSettingsService:
    def __init__(self, db: AsyncSession, *, clock: Callable[[], datetime] = _utcnow) -> None:
        self._db = db
        self._clock = clock

    async def get(self, household_id: str) -> AutomationSettingsOut:
        return _out(household_id, await self._db.get(AutomationHomeSettings, household_id))

    async def set_paused(self, *, household_id: str, user_id: uuid.UUID, paused: bool) -> AutomationSettingsOut:
        """Pause or resume the home. Pausing an already paused home keeps the original time and person."""
        row = await self._db.get(AutomationHomeSettings, household_id)
        if row is None:
            row = AutomationHomeSettings(household_id=household_id, paused=False)
            self._db.add(row)
        cancelled = 0
        if paused:
            if not row.paused:
                row.paused, row.paused_at, row.paused_by = True, self._clock(), user_id
            cancelled = await self._cancel_waiting(household_id)
        else:
            row.paused, row.paused_at, row.paused_by = False, None, None
        await self._db.flush()
        return _out(household_id, row).model_copy(update={"cancelled_confirmations": cancelled})

    async def _cancel_waiting(self, household_id: str) -> int:
        rows = (
            await self._db.execute(
                select(ActionProposal).where(ActionProposal.household_id == household_id, ActionProposal.status.in_(_WAITING))
            )
        ).scalars().all()
        now = self._clock()
        for proposal in rows:
            proposal.status, proposal.expires_at, proposal.updated_at = "cancelled", None, now
            proposal.reasons_json = json.dumps([PAUSED_REASON])
            self._db.add(
                ActionAuditEvent(
                    proposal_id=proposal.id,
                    user_id=proposal.user_id,
                    household_id=household_id,
                    event="cancelled",
                    reasons_json=proposal.reasons_json,
                    checks_json=proposal.checks_json,
                    command_id=proposal.command_id,
                )
            )
        return len(rows)


def _out(household_id: str, row: AutomationHomeSettings | None) -> AutomationSettingsOut:
    if row is None or not row.paused:
        return AutomationSettingsOut(household_id=household_id, paused=False)
    return AutomationSettingsOut(household_id=household_id, paused=True, paused_at=_aware(row.paused_at), paused_by=row.paused_by)


def _aware(value: datetime | None) -> datetime | None:
    """SQLite returns naive datetimes; Postgres returns aware ones. Naive is UTC."""
    return value.replace(tzinfo=timezone.utc) if value is not None and value.tzinfo is None else value
