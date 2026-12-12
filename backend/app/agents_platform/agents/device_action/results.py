"""
Record what the device actually did with a queued command (docs/ARCHITECTURE.md §4.4).

A confirmed command goes API -> outbox -> RabbitMQ -> the device (the simulator). The device applies it, or refuses it,
and publishes an acknowledgement on `DEVICE_RESULT_ROUTING_KEY`:

    {"command_id", "household_id", "device", "command",
     "status": "applied" | "rejected" | "failed", "reason": <code or null>,
     "power_kw": <draw the device recorded after applying>, "applied_at": <ISO time>}

device-worker passes it to `record_device_result`, which moves the proposal from `queued` to `applied` or `failed` with
the device's reason, writes the audit row, the device override (applied) or the user's notification (failed).

Rules that keep this safe with an at-least-once broker:

* **Only a queued proposal moves.** The row is locked first, so an acknowledgement and the timeout sweep never both
  decide one proposal. A duplicate acknowledgement finds it already ended and changes nothing.
* **A late acknowledgement is handled once.** "Applied" after the proposal failed only for silence (the timeout) corrects
  it to applied and tells the user (`_correct_late_apply`): the device is running, so the app must say so. Any other
  disagreement (cancelled, expired, a real failure, or a rejection after the timeout) is kept as one `late_result` audit
  event and the proposal stays as it is.
* **No acknowledgement is a failure.** `fail_unconfirmed` fails proposals whose command was sent more than
  `DEVICE_COMMAND_ACK_TIMEOUT_SECONDS` ago without an answer: "no confirmation from the device". A command still in the
  outbox (not yet sent) is the relay's to retry or drop, not this sweep's.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents_platform.agents.device_action import states
from app.agents_platform.agents.device_action.execution import _activate_override, _audit, _notify
from app.agents_platform.agents.device_action.models import ActionAuditEvent, ActionProposal, DeviceCommandOutbox
from app.agents_platform.agents.device_action.outbox import SENT
from app.agents_platform.agents.device_action.safety import LEVEL_COMMAND, explain
from app.core.metrics import ACTION_PROPOSALS

logger = logging.getLogger("volta.actions.results")

APPLIED, REJECTED, FAILED = "applied", "rejected", "failed"
RESULT_STATUSES = frozenset({APPLIED, REJECTED, FAILED})
NO_CONFIRMATION = "device_no_confirmation"
LATE_RESULT = "late_result"
# Reasons a device may give. Anything else (or none) is recorded as `device_error`, so a device can never put arbitrary
# text in front of the user.
DEVICE_REASONS = frozenset(
    {
        "unknown_device",
        "not_controllable",
        "exceeds_inverter_capacity",
        "battery_below_reserve",
        "invalid_command",
        "home_not_simulated",
        "device_error",
    }
)
_CODE = re.compile(r"^[a-z_]{1,48}$")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def device_reason(raw: Any) -> str:
    code = str(raw or "").strip().lower()
    return code if _CODE.match(code) and code in DEVICE_REASONS else "device_error"


async def record_device_result(db: AsyncSession, payload: dict[str, Any], *, now: datetime | None = None) -> dict[str, Any]:
    """Apply one acknowledgement. The caller commits. Returns what was decided (for the log and tests)."""
    command_id = str(payload.get("command_id") or "")
    status = payload.get("status")
    if not command_id or status not in RESULT_STATUSES:
        return {"status": "invalid", "command_id": command_id or None}
    proposal = (
        await db.execute(select(ActionProposal).where(ActionProposal.command_id == command_id).with_for_update())
    ).scalar_one_or_none()
    if proposal is None:
        return {"status": "unknown_command", "command_id": command_id}
    if payload.get("household_id") != proposal.household_id or payload.get("device") not in (None, proposal.device):
        # Not the command this id was issued for: never let it decide another home's or device's proposal.
        logger.warning("device result does not match its command id=%s", command_id)
        return {"status": "mismatch", "command_id": command_id}
    target = states.APPLIED if status == APPLIED else states.FAILED
    if target == states.APPLIED and _failed_only_for_silence(proposal):
        # The timeout told the user it failed, but the device did apply it: the device is now running, so the app must
        # say so. Correct the record and tell the user, instead of leaving "failed" on screen while the device is on.
        return await _correct_late_apply(db, proposal, payload, now or _utcnow())
    if proposal.status != states.QUEUED:
        return await _already_ended(db, proposal, payload, target)

    moment = now or _utcnow()
    proposal.status = target
    proposal.updated_at = moment
    ACTION_PROPOSALS.labels(status=target).inc()
    if target == states.APPLIED:
        _audit(db, proposal, event="applied", command_id=command_id)
        await _activate_override(db, proposal, await _override_values(db, proposal, payload), moment)
        await db.flush()
        return {"status": "applied", "applied": True, "command_id": command_id}

    reason = device_reason(payload.get("reason"))
    await _fail(db, proposal, reason, moment)
    return {"status": "failed", "applied": False, "reason": reason, "command_id": command_id}


async def fail_unconfirmed(db: AsyncSession, *, timeout_seconds: float, now: datetime | None = None, limit: int = 100) -> int:
    """
    Fail queued proposals the device never answered. Returns how many. The caller commits.

    The clock starts when the command was sent (the outbox row's `sent_at`); with the outbox switched off there is no
    row and it starts when the proposal was queued.
    """
    moment = now or _utcnow()
    cutoff = moment - timedelta(seconds=timeout_seconds)
    statement = (
        select(ActionProposal)
        .outerjoin(DeviceCommandOutbox, DeviceCommandOutbox.command_id == ActionProposal.command_id)
        .where(
            ActionProposal.status == states.QUEUED,
            ActionProposal.command_id.is_not(None),
            or_(
                and_(DeviceCommandOutbox.id.is_not(None), DeviceCommandOutbox.status == SENT, DeviceCommandOutbox.sent_at <= cutoff),
                and_(DeviceCommandOutbox.id.is_(None), ActionProposal.updated_at <= cutoff),
            ),
        )
        .order_by(ActionProposal.updated_at)
        .limit(limit)
        .with_for_update(of=ActionProposal, skip_locked=True)
    )
    proposals = list((await db.execute(statement)).scalars())
    for proposal in proposals:
        ACTION_PROPOSALS.labels(status=states.FAILED).inc()
        await _fail(db, proposal, NO_CONFIRMATION, moment)
        logger.warning("device did not confirm command id=%s within %ss", proposal.command_id, timeout_seconds)
    return len(proposals)


async def _fail(db: AsyncSession, proposal: ActionProposal, reason: str, now: datetime) -> None:
    proposal.status = states.FAILED
    proposal.updated_at = now
    # The card and the API message read the reason from here (`service._from_row` -> `safety.explain`).
    proposal.reasons_json = json.dumps([reason])
    _audit(db, proposal, event="failed", command_id=proposal.command_id)
    await _notify(
        db,
        user_id=proposal.user_id,
        household_id=proposal.household_id,
        kind="device_command_failed",
        title="Device command failed",
        body=explain(states.FAILED, [reason], proposal.device, proposal.command),
        ref_id=proposal.id,
    )
    await db.flush()


def _failed_only_for_silence(proposal: ActionProposal) -> bool:
    if proposal.status != states.FAILED:
        return False
    try:
        return json.loads(proposal.reasons_json or "[]") == [NO_CONFIRMATION]
    except ValueError:
        return False


async def _correct_late_apply(db: AsyncSession, proposal: ActionProposal, payload: dict[str, Any], moment: datetime) -> dict[str, Any]:
    proposal.status = states.APPLIED
    proposal.updated_at = moment
    proposal.reasons_json = json.dumps([])
    ACTION_PROPOSALS.labels(status=states.APPLIED).inc()
    _audit(db, proposal, event="applied_late", command_id=proposal.command_id)
    await _activate_override(db, proposal, await _override_values(db, proposal, payload), moment)
    await _notify(
        db,
        user_id=proposal.user_id,
        household_id=proposal.household_id,
        kind="device_command_applied_late",
        title="Device confirmed late",
        body=f"Late confirmation: the device did apply \"{proposal.command}\" on {proposal.device}. It is running now.",
        ref_id=proposal.id,
    )
    await db.flush()
    logger.warning("device confirmed command id=%s after the timeout; proposal corrected to applied", proposal.command_id)
    return {"status": "applied_late", "applied": True, "command_id": proposal.command_id}


async def _already_ended(db: AsyncSession, proposal: ActionProposal, payload: dict[str, Any], target: str) -> dict[str, Any]:
    command_id = proposal.command_id
    if proposal.status == target:
        return {"status": "duplicate", "applied": target == states.APPLIED, "command_id": command_id}
    # The device disagrees with how the proposal ended (after the user cancelled, or it expired, or a real failure).
    # Keep the evidence once. (Applied after a timeout is corrected instead: `_correct_late_apply`.)
    seen = await db.scalar(
        select(ActionAuditEvent.id).where(ActionAuditEvent.proposal_id == proposal.id, ActionAuditEvent.event == LATE_RESULT).limit(1)
    )
    if seen is None:
        db.add(
            ActionAuditEvent(
                proposal_id=proposal.id,
                user_id=proposal.user_id,
                household_id=proposal.household_id,
                event=LATE_RESULT,
                reasons_json=json.dumps(
                    [f"device_{payload.get('status')}"] + ([device_reason(payload["reason"])] if payload.get("reason") else [])
                ),
                checks_json=proposal.checks_json,
                command_id=command_id,
            )
        )
        await db.flush()
        logger.warning(
            "late device result id=%s proposal=%s device_status=%s", command_id, proposal.status, payload.get("status")
        )
    return {"status": "late", "proposal_status": proposal.status, "command_id": command_id}


async def _override_values(db: AsyncSession, proposal: ActionProposal, payload: dict[str, Any]) -> dict[str, Any]:
    """What the override row records: the command as sent, with the draw the device reported once it applied it."""
    sent = await db.scalar(select(DeviceCommandOutbox.payload_json).where(DeviceCommandOutbox.command_id == proposal.command_id))
    command = json.loads(sent) if sent else {}
    observed = payload.get("power_kw")
    power = observed if isinstance(observed, (int, float)) and not isinstance(observed, bool) else command.get("power_kw")
    name = proposal.command or str(payload.get("command") or "")
    return {
        "device": proposal.device,
        "command": name if name in {"on", "off", LEVEL_COMMAND} else "on",  # `schedule` runs the device: an on override
        "duration_minutes": proposal.duration_minutes or command.get("duration_minutes"),
        "power_kw": float(power) if power is not None else None,
        "command_id": proposal.command_id,
    }
