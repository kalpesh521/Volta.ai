"""Propose a device action, pause for confirmation, then queue it."""
from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timedelta, timezone

from langgraph.types import Command
from sqlalchemy import and_, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents_platform.ambient.acted import ActedOrigin, ActedSignal, ActedSink
from app.core.config import settings
from app.core.exceptions import AppError, ForbiddenError
from app.core.metrics import ACTION_PROPOSALS
from app.agents_platform.agents.device_action.graph import ActionRuntime
from app.agents_platform.agents.device_action.models import ActionAuditEvent, ActionProposal, DeviceOverride
from app.modules.assistant.notifications.cache import notification_cache
from app.modules.assistant.notifications.deliver import save_notification
from app.modules.assistant.notifications.models import HomeNotification
from app.agents_platform.agents.device_action.outbox import OutboxPublisher
from app.agents_platform.agents.device_action.publisher import CommandPublisher
from app.agents_platform.agents.device_action.parse import parse_control_request
from app.agents_platform.agents.device_action.safety import LEVEL_COMMAND, explain
from app.agents_platform.agents.device_action.schemas import ActionOrigin, ActionProvenanceOut, ActionResponse, ActionStatus
from app.agents_platform.automation.home_settings import PAUSED_MESSAGE, PAUSED_REASON, HomeAutomationPausedError, is_home_paused
from app.modules.energy.service import EnergyService
from app.modules.onboarding.models import SolarSystem
from app.modules.onboarding.repository import OnboardingRepository
from langgraph.graph.state import CompiledStateGraph

logger = logging.getLogger("volta.actions")

# `confirming` is a short-lived claim held while the graph resumes. It makes a proposal
# single-use: of two concurrent confirmations only one can move the row out of AWAITING.
AWAITING = "awaiting_confirmation"
CONFIRMING = "confirming"
_OPEN = (AWAITING, CONFIRMING)
_APP_ORIGIN = ActionOrigin()
LIST_LIMIT_MAX = 50


class ProposalExpiredError(AppError):
    status_code = 409
    code = "proposal_expired"

    def __init__(self, message: str = "This confirmation expired. Ask again.") -> None:
        super().__init__(message)


class ActionService:
    def __init__(
        self,
        *,
        db: AsyncSession,
        energy: EnergyService,
        graph: CompiledStateGraph,
        publisher: CommandPublisher,
        on_acted: ActedSink | None = None,
    ) -> None:
        self._db = db
        self._energy = energy
        self._graph = graph
        self._publisher = publisher
        # Told when the user's confirmation was accepted (the Recommender uses it to mark advice as acted). The sink
        # never raises, and runs only after a user's `confirmed=True` produced a queued command.
        self._on_acted = on_acted

    async def propose(
        self,
        system: SolarSystem,
        user_id: uuid.UUID,
        question: str,
        *,
        origin: ActionOrigin | None = None,
    ) -> ActionResponse:
        """
        Run the safety checks for `question` and store the proposal; nothing is applied until the user confirms.

        `origin` records who asked. The Volta app (Suryaa, the REST endpoint) passes nothing and is stored as "app"; the
        MCP server passes the client's name and the provenance gate's decision, which the app shows next to the
        proposal so the user knows the request came from outside before confirming it.
        """
        if system.user_id != user_id:
            raise ForbiddenError("This home is not yours.")
        origin = origin or _APP_ORIGIN
        if await is_home_paused(self._db, system.household_id):
            return await self._refuse_paused(system, user_id, question, origin)
        proposal_id = uuid.uuid4().hex
        state = await self._invoke(
            system,
            {"proposal_id": proposal_id, "question": question, "household_id": system.household_id, "user_id": str(user_id)},
            proposal_id,
        )
        expires_at = _utcnow() + timedelta(seconds=settings.ACTION_CONFIRMATION_TTL_SECONDS)
        response = _response(proposal_id, state, expires_at=expires_at)
        row = await self._save(
            response,
            user_id=user_id,
            household_id=system.household_id,
            question=question,
            expires_at=expires_at if response.status == AWAITING else None,
            origin=origin,
        )
        response = response.model_copy(update=_origin_fields(row))
        await self._audit(response, user_id=user_id, household_id=system.household_id, event=_audit_event(response.status))
        ACTION_PROPOSALS.labels(status=response.status).inc()
        if response.status == AWAITING:
            await self._notify_waiting(user_id, system.household_id, proposal_id, response)
        logger.info(
            "action propose id=%s household=%s status=%s device=%s command=%s reasons=%s",
            proposal_id,
            system.household_id,
            response.status,
            response.device,
            response.command,
            ",".join(response.reasons),
        )
        return response

    async def confirm(self, system: SolarSystem, user_id: uuid.UUID, proposal_id: str, confirmed: bool) -> ActionResponse:
        return await self._resume(system, user_id, proposal_id, confirmed, rejected=False)

    async def reject(self, system: SolarSystem, user_id: uuid.UUID, proposal_id: str) -> ActionResponse:
        return await self._resume(system, user_id, proposal_id, False, rejected=True)

    async def cancel(self, system: SolarSystem, user_id: uuid.UUID, proposal_id: str) -> ActionResponse:
        proposal = await self._owned(proposal_id, user_id, system.household_id)
        if proposal.status == "queued":
            proposal.status = "cancelled"
            proposal.updated_at = _utcnow()
            await self._audit_row(proposal, event="cancelled")
            await self._db.flush()
            return await self.get(system, user_id, proposal_id)
        if proposal.status != AWAITING:
            raise ProposalExpiredError("This action can no longer be cancelled.")
        return await self._resume(system, user_id, proposal_id, False, rejected=False)

    async def get(self, system: SolarSystem, user_id: uuid.UUID, proposal_id: str) -> ActionResponse:
        proposal = await self._owned(proposal_id, user_id, system.household_id)
        return _from_row(proposal, await self._events(proposal_id))

    async def list_for_home(
        self,
        system: SolarSystem,
        user_id: uuid.UUID,
        *,
        status: ActionStatus | None = None,
        limit: int = 20,
    ) -> list[ActionResponse]:
        """
        The caller's proposals for this home, newest first, each with its audit trail.

        `status` filters on the status the caller would see (`_from_row`), not the raw column: a proposal past its
        deadline reads as "expired" before the sweep records it, and a short-lived CONFIRMING claim reads as awaiting.
        So `awaiting_confirmation` returns only proposals the user can still confirm, which is what a "waiting for
        you" list needs. Audit events for all returned rows are loaded in one query.
        """
        limit = max(1, min(limit, LIST_LIMIT_MAX))
        query = select(ActionProposal).where(
            ActionProposal.user_id == user_id, ActionProposal.household_id == system.household_id
        )
        if status is not None:
            query = query.where(_status_filter(status, _utcnow()))
        result = await self._db.execute(
            query.order_by(ActionProposal.created_at.desc(), ActionProposal.id.desc()).limit(limit)
        )
        rows = list(result.scalars())
        events = await self._events_for([row.id for row in rows])
        return [_from_row(row, events.get(row.id, [])) for row in rows]

    async def _resume(
        self,
        system: SolarSystem,
        user_id: uuid.UUID,
        proposal_id: str,
        confirmed: bool,
        *,
        rejected: bool,
    ) -> ActionResponse:
        proposal = await self._owned(proposal_id, user_id, system.household_id)
        system = await self._proposal_home(proposal, system)
        if proposal.status != AWAITING:
            raise ProposalExpiredError("This action is no longer waiting for confirmation.")
        if _is_expired(proposal.expires_at):
            raise ProposalExpiredError()
        if confirmed and await is_home_paused(self._db, system.household_id):
            raise HomeAutomationPausedError()
        # A finished thread has no pending step, so a second resume can never publish again,
        # even if the database row was rolled back after the first one.
        snapshot = await self._graph.aget_state({"configurable": {"thread_id": proposal_id}})
        if snapshot is None or not snapshot.values or not snapshot.next:
            raise ProposalExpiredError()
        if not await self._claim(proposal_id):
            raise ProposalExpiredError("This action is no longer waiting for confirmation.")
        await self._db.refresh(proposal)
        state = await self._invoke(system, Command(resume={"confirmed": confirmed}), proposal_id)
        response = _response(proposal_id, state)
        ACTION_PROPOSALS.labels(status=response.status).inc()
        if rejected and response.status == "cancelled":
            response = response.model_copy(update={"status": "rejected", "message": explain("rejected", response.reasons, response.device, response.command)})
        proposal.status = response.status
        proposal.reasons_json = json.dumps(response.reasons)
        proposal.checks_json = json.dumps(response.checks)
        proposal.command_id = response.command_id
        proposal.device = response.device
        proposal.command = response.command
        proposal.duration_minutes = state.get("duration_minutes")
        proposal.expires_at = None
        proposal.updated_at = _utcnow()
        if confirmed and response.status == "queued":
            await self._audit(response, user_id=user_id, household_id=system.household_id, event="confirmed")
            if self._on_acted is not None and response.device and response.command:
                await self._on_acted(
                    ActedSignal(user_id, system.household_id, response.device, response.command, _utcnow(), ActedOrigin.DEVICE_CONFIRMED)
                )
        event = "rejected" if rejected else _audit_event(response.status)
        await self._audit(response, user_id=user_id, household_id=system.household_id, event=event)
        await self._close_waiting_notice(user_id, proposal.household_id, proposal_id)
        await self._db.flush()
        # The confirm/reject response describes the same proposal as GET does, including who asked for it.
        response = response.model_copy(update=_origin_fields(proposal))
        logger.info(
            "action confirm id=%s status=%s command_id=%s reasons=%s",
            proposal_id,
            response.status,
            response.command_id,
            ",".join(response.reasons),
        )
        return response

    async def _invoke(self, system: SolarSystem, payload, proposal_id: str) -> dict:
        from app.core.config import settings

        runtime = ActionRuntime(
            energy=self._energy,
            system=system,
            publisher=OutboxPublisher(self._db) if settings.DEVICE_COMMAND_OUTBOX_ENABLED else self._publisher,
            settings=settings,
            active_commands=await self._active_commands(system.household_id),
            home_paused=await is_home_paused(self._db, system.household_id),
        )
        return await self._graph.ainvoke(
            payload,
            context=runtime,
            config={"configurable": {"thread_id": proposal_id}, "recursion_limit": 15},
        )

    async def _refuse_paused(
        self, system: SolarSystem, user_id: uuid.UUID, question: str, origin: ActionOrigin
    ) -> ActionResponse:
        """The home's automation kill switch is on: record the request as refused, without running the graph."""
        response = ActionResponse(
            proposal_id=uuid.uuid4().hex,
            status="rejected",
            reasons=[PAUSED_REASON],
            checks={PAUSED_REASON: "blocked"},
            message=PAUSED_MESSAGE,
        )
        row = await self._save(
            response, user_id=user_id, household_id=system.household_id, question=question, expires_at=None, origin=origin
        )
        await self._audit(response, user_id=user_id, household_id=system.household_id, event="safety_rejected")
        ACTION_PROPOSALS.labels(status=response.status).inc()
        return response.model_copy(update=_origin_fields(row))

    async def _claim(self, proposal_id: str) -> bool:
        """Atomically move AWAITING to CONFIRMING. False means another request got there first."""
        result = await self._db.execute(
            update(ActionProposal)
            .where(ActionProposal.id == proposal_id, ActionProposal.status == AWAITING)
            .values(status=CONFIRMING, updated_at=_utcnow())
            .execution_options(synchronize_session=False)
        )
        return result.rowcount == 1

    async def _save(
        self,
        response: ActionResponse,
        *,
        user_id: uuid.UUID,
        household_id: str,
        question: str,
        expires_at: datetime | None,
        origin: ActionOrigin,
    ) -> ActionProposal:
        row = ActionProposal(
            id=response.proposal_id,
            user_id=user_id,
            household_id=household_id,
            question=question[:500],
            device=response.device,
            command=response.command,
            duration_minutes=response.duration_minutes,
            status=response.status,
            reasons_json=json.dumps(response.reasons),
            checks_json=json.dumps(response.checks),
            command_id=response.command_id,
            expires_at=expires_at,
            origin=origin.kind,
            origin_client=origin.client,
            provenance_json=origin.provenance.model_dump_json() if origin.provenance is not None else None,
        )
        self._db.add(row)
        await self._db.flush()
        return row

    async def _active_commands(self, household_id: str) -> frozenset[tuple[str, str]]:
        now = _utcnow()
        result = await self._db.execute(
            select(DeviceOverride).where(
                DeviceOverride.household_id == household_id,
                DeviceOverride.status == "active",
            )
        )
        pairs: list[tuple[str, str]] = []
        for row in result.scalars():
            expires = row.expires_at
            if expires is not None and expires.tzinfo is None:
                expires = expires.replace(tzinfo=timezone.utc)
            if expires is not None and expires <= now:
                continue
            pairs.append((row.device, row.command))
        return frozenset(pairs)

    async def _audit(self, response: ActionResponse, *, user_id: uuid.UUID, household_id: str, event: str) -> None:
        self._db.add(
            ActionAuditEvent(
                proposal_id=response.proposal_id,
                user_id=user_id,
                household_id=household_id,
                event=event,
                reasons_json=json.dumps(response.reasons),
                checks_json=json.dumps(response.checks),
                command_id=response.command_id,
            )
        )
        await self._db.flush()

    async def _audit_row(self, proposal: ActionProposal, *, event: str) -> None:
        self._db.add(
            ActionAuditEvent(
                proposal_id=proposal.id,
                user_id=proposal.user_id,
                household_id=proposal.household_id,
                event=event,
                reasons_json=proposal.reasons_json,
                checks_json=proposal.checks_json,
                command_id=proposal.command_id,
            )
        )

    async def _events(self, proposal_id: str) -> list[ActionAuditEvent]:
        result = await self._db.execute(
            select(ActionAuditEvent)
            .where(ActionAuditEvent.proposal_id == proposal_id)
            .order_by(ActionAuditEvent.created_at.asc())
        )
        return list(result.scalars())

    async def _events_for(self, proposal_ids: list[str]) -> dict[str, list[ActionAuditEvent]]:
        """Audit events of several proposals in one query, grouped by proposal, oldest first."""
        if not proposal_ids:
            return {}
        result = await self._db.execute(
            select(ActionAuditEvent)
            .where(ActionAuditEvent.proposal_id.in_(proposal_ids))
            .order_by(ActionAuditEvent.created_at.asc())
        )
        grouped: dict[str, list[ActionAuditEvent]] = {}
        for event in result.scalars():
            grouped.setdefault(event.proposal_id, []).append(event)
        return grouped

    async def _notify_waiting(self, user_id: uuid.UUID, household_id: str, proposal_id: str, response: ActionResponse) -> None:
        """Tell the user a proposal waits for them; one made by an MCP client says which client asked."""
        device = (response.device or "device").replace("_", " ")
        what = (
            f"Confirm setting the {device} to {response.level_percent:g}% of its rated power"
            if response.command == LEVEL_COMMAND and response.level_percent is not None
            else f"Confirm turning {response.command} the {device}"
        )
        if response.origin == "mcp" and response.origin_client:
            what += f" (requested by {response.origin_client} via MCP)"
        await save_notification(
            self._db,
            user_id=user_id,
            household_id=household_id,
            kind="action_waiting_confirmation",
            title="Action waiting for confirmation",
            body=f"{what}.",
            ref_id=proposal_id,
            # Each proposal is its own decision: the default "one unread per kind" would hide every proposal made while
            # an older one's notice is still unread. Volume is bounded by the duplicate-action check and the MCP rate limit.
            dedupe="none",
        )

    async def _close_waiting_notice(self, user_id: uuid.UUID, household_id: str, proposal_id: str) -> None:
        """The proposal was answered: its "waiting for confirmation" notice no longer asks anything, so mark it read."""
        result = await self._db.execute(
            update(HomeNotification)
            .where(
                HomeNotification.user_id == user_id,
                HomeNotification.household_id == household_id,
                HomeNotification.kind == "action_waiting_confirmation",
                HomeNotification.ref_id == proposal_id,
                HomeNotification.read_at.is_(None),
            )
            .values(read_at=_utcnow())
            .execution_options(synchronize_session=False)
        )
        if result.rowcount:
            await notification_cache.invalidate(str(user_id), household_id)

    async def _owned(self, proposal_id: str, user_id: uuid.UUID, household_id: str) -> ActionProposal:
        """
        The caller's proposal. It may belong to another of the caller's homes than the requested one (a proposal made in
        `/v2/assistant/{household_id}/ask/stream` confirmed from a screen that sent no home): that home must still be
        the caller's today. Anyone else's proposal, or one for a home the caller no longer owns, is "not found".
        """
        result = await self._db.execute(select(ActionProposal).where(ActionProposal.id == proposal_id))
        proposal = result.scalar_one_or_none()
        if proposal is None or proposal.user_id != user_id:
            raise ProposalExpiredError("Action not found.")
        if proposal.household_id != household_id and await self._owned_home(proposal.household_id, user_id) is None:
            raise ProposalExpiredError("Action not found.")
        return proposal

    async def _owned_home(self, household_id: str, user_id: uuid.UUID) -> SolarSystem | None:
        """That home if the user owns it and finished onboarding it, else None."""
        # The same loader the access dependency uses, so the graph sees battery/grid config already loaded.
        home = await OnboardingRepository(self._db).get_system_by_household(household_id)
        return home if home is not None and home.user_id == user_id and home.is_complete else None

    async def _proposal_home(self, proposal: ActionProposal, requested: SolarSystem) -> SolarSystem:
        """The home a proposal is resumed against: always its own, so checks and commands target the right house."""
        if proposal.household_id == requested.household_id:
            return requested
        home = await self._owned_home(proposal.household_id, proposal.user_id)
        if home is None:
            raise ProposalExpiredError("Action not found.")
        return home


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: datetime) -> datetime:
    """SQLite returns naive datetimes; Postgres returns aware ones. Treat naive as UTC."""
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def _is_expired(expires_at: datetime | None) -> bool:
    return expires_at is not None and _aware(expires_at) <= _utcnow()


def _response(proposal_id: str, state: dict, *, expires_at: datetime | None = None) -> ActionResponse:
    interrupted = bool(state.get("__interrupt__"))
    decision = state.get("decision")
    if interrupted or decision == "propose":
        status = "awaiting_confirmation"
    elif decision in {"rejected", "reject"}:
        status = "rejected"
    elif decision == "cancelled":
        status = "cancelled"
    elif decision == "queued":
        status = "queued"
    elif decision == "applied":
        status = "applied"
    elif decision == "failed":
        status = "failed"
    else:
        status = "rejected"
    reasons = list(state.get("reasons") or [])
    device = state.get("device")
    command = state.get("command")
    level = state.get("level_percent") if command == LEVEL_COMMAND else None
    return ActionResponse(
        proposal_id=proposal_id,
        status=status,  # type: ignore[arg-type]
        device=device,
        command=command,
        reasons=reasons,
        checks=dict(state.get("checks") or {}),
        message=explain(status, reasons, device, command, level),
        command_id=state.get("command_id"),
        duration_minutes=state.get("duration_minutes"),
        level_percent=level,
        expires_at=expires_at if status == AWAITING else None,
    )


def _audit_event(status: str) -> str:
    return {
        "awaiting_confirmation": "proposed",
        "rejected": "safety_rejected",
        "cancelled": "cancelled",
        "queued": "queued",
        "applied": "applied",
        "failed": "failed",
    }.get(status, status)


def _status_filter(status: ActionStatus, now: datetime):
    """SQL condition matching rows whose effective status (as `_from_row` computes it) is `status`."""
    open_row = ActionProposal.status.in_(_OPEN)
    if status == AWAITING:
        # Still confirmable. A row with no deadline is confirmable too (`_resume` only refuses a past one); `propose`
        # always sets one, so this only matters for rows written by hand.
        return and_(open_row, or_(ActionProposal.expires_at.is_(None), ActionProposal.expires_at > now))
    if status == "expired":
        # Swept by maintenance, or past the deadline and not swept yet.
        return or_(
            ActionProposal.status == "expired",
            and_(open_row, ActionProposal.expires_at.is_not(None), ActionProposal.expires_at <= now),
        )
    return ActionProposal.status == status


def _provenance(raw: str | None) -> ActionProvenanceOut | None:
    if not raw:
        return None
    try:
        return ActionProvenanceOut.model_validate_json(raw)
    except ValueError:
        # Written by this service from a validated model, so this means a hand-edited row: show the proposal anyway.
        logger.warning("action proposal has unreadable provenance_json")
        return None


def _origin_fields(proposal: ActionProposal) -> dict:
    """The "who asked, and when" fields of an ActionResponse, read from the stored row."""
    return {
        "origin": proposal.origin or "app",
        "origin_client": proposal.origin_client,
        "request_text": proposal.question,
        "provenance": _provenance(proposal.provenance_json),
        "created_at": proposal.created_at,
    }


def _from_row(proposal: ActionProposal, events: list[ActionAuditEvent]) -> ActionResponse:
    reasons = json.loads(proposal.reasons_json or "[]")
    checks = json.loads(proposal.checks_json or "{}")
    # A proposal nobody answered in time reads as expired even before the sweep records it.
    status = AWAITING if proposal.status == CONFIRMING else proposal.status
    if status == AWAITING and _is_expired(proposal.expires_at):
        status = "expired"
    # The proposal row has no level column (a migration is a separate decision, tracker 4.2b), so the level is read back from
    # the request it was parsed from: parsing is deterministic, so this is the number that was checked and confirmed.
    level = parse_control_request(proposal.question).level_percent if proposal.command == LEVEL_COMMAND else None
    return ActionResponse(
        proposal_id=proposal.id,
        status=status,  # type: ignore[arg-type]
        device=proposal.device,
        command=proposal.command,
        duration_minutes=proposal.duration_minutes,
        level_percent=level,
        reasons=reasons,
        checks=checks,
        message=explain(status, reasons, proposal.device, proposal.command, level),
        command_id=proposal.command_id,
        expires_at=proposal.expires_at if status == AWAITING else None,
        audit=[
            {"event": event.event, "command_id": event.command_id, "created_at": event.created_at}
            for event in events
        ],
        **_origin_fields(proposal),
    )
