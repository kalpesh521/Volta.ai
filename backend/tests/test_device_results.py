"""
Real end-to-end confirmation of device commands (docs/ARCHITECTURE.md §4.4, §15 gap 6).

A queued proposal ends `applied` or `failed` only from what the device (the simulator) reports, or `failed` when it
reports nothing in time. Duplicates change nothing, and a late answer never brings an ended proposal back.
"""
from __future__ import annotations

import json
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from app.agents_platform.agents.device_action import states
from app.agents_platform.agents.device_action.models import ActionProposal, DeviceCommandOutbox, DeviceOverride
from app.agents_platform.agents.device_action.outbox import PENDING, SENT, OutboxPublisher
from app.agents_platform.agents.device_action.results import (
    LATE_RESULT,
    NO_CONFIRMATION,
    device_reason,
    fail_unconfirmed,
    record_device_result,
)
from app.agents_platform.agents.device_action.service import _from_row
from app.core.config import Settings
from app.modules.assistant.notifications.models import HomeNotification
from app.workers import device_commands as worker
from tests.test_device_outbox import command, events, make_user, queued_proposal, row_of

TIMEOUT = 30


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def sent_command(db, *, status: str = states.QUEUED, sent_ago: float = 1.0, power_kw: float = 2.0):
    """A confirmed command the relay has delivered `sent_ago` seconds ago, with its queued proposal."""
    user = await make_user(db)
    cmd = command(user_id=user.id)
    cmd = replace(cmd, power_kw=power_kw)
    proposal = await queued_proposal(db, user, cmd, status)
    proposal.duration_minutes = 30
    await OutboxPublisher(db).publish(cmd)
    row = await row_of(db, cmd.command_id)
    row.status, row.sent_at = SENT, _now() - timedelta(seconds=sent_ago)
    await db.flush()
    return cmd, proposal


def ack(cmd, status: str = "applied", **extra) -> dict:
    return {"command_id": cmd.command_id, "household_id": cmd.household_id, "device": cmd.device, "command": cmd.command,
            "status": status, "reason": None, "power_kw": 1.8 if status == "applied" else None,
            "applied_at": _now().isoformat(), **extra}


async def overrides(db, command_id) -> list[DeviceOverride]:
    return list((await db.execute(select(DeviceOverride).where(DeviceOverride.command_id == command_id))).scalars())


async def notes(db, proposal_id) -> list[HomeNotification]:
    return list((await db.execute(select(HomeNotification).where(HomeNotification.ref_id == proposal_id))).scalars())


async def reload(db, proposal) -> ActionProposal:
    await db.refresh(proposal)
    return proposal


# --- the device's answer decides -------------------------------------------------------------------


async def test_an_applied_ack_applies_the_proposal_with_the_draw_the_device_reported(db_session):
    cmd, proposal = await sent_command(db_session)

    result = await record_device_result(db_session, ack(cmd))

    assert result["status"] == "applied"
    assert (await reload(db_session, proposal)).status == states.APPLIED
    assert (await events(db_session, proposal.id)).count("applied") == 1
    [override] = await overrides(db_session, cmd.command_id)
    assert (override.status, override.device, override.command) == ("active", "water_heater", "on")
    assert override.power_kw == 1.8, "what the device drew, not the 2.0 kW that was asked for"
    assert override.duration_minutes == 30 and override.expires_at is not None
    assert await notes(db_session, proposal.id) == []


async def test_without_an_observed_draw_the_override_keeps_the_commanded_power(db_session):
    cmd, _ = await sent_command(db_session)
    await record_device_result(db_session, ack(cmd, power_kw=None))
    [override] = await overrides(db_session, cmd.command_id)
    assert override.power_kw == 2.0


async def test_a_rejected_ack_fails_the_proposal_with_the_devices_reason_and_tells_the_user(db_session):
    cmd, proposal = await sent_command(db_session)

    result = await record_device_result(db_session, ack(cmd, "rejected", reason="exceeds_inverter_capacity"))

    assert result == {"status": "failed", "applied": False, "reason": "exceeds_inverter_capacity", "command_id": cmd.command_id}
    proposal = await reload(db_session, proposal)
    assert proposal.status == states.FAILED
    assert json.loads(proposal.reasons_json) == ["exceeds_inverter_capacity"]
    assert (await events(db_session, proposal.id)).count("failed") == 1
    assert await overrides(db_session, cmd.command_id) == []
    [note] = await notes(db_session, proposal.id)
    assert note.kind == "device_command_failed" and "more than the inverter can supply" in note.body
    # What the card shows: the device's reason, not a generic "not sent".
    response = _from_row(proposal, [])
    assert response.status == "failed" and response.reasons == ["exceeds_inverter_capacity"]
    assert "more than the inverter can supply" in response.message


async def test_a_failed_ack_for_a_home_the_device_does_not_run_reads_as_not_connected(db_session):
    cmd, proposal = await sent_command(db_session)
    await record_device_result(db_session, ack(cmd, "failed", reason="home_not_simulated"))
    proposal = await reload(db_session, proposal)
    assert proposal.status == states.FAILED
    assert "not connected" in _from_row(proposal, []).message


async def test_a_reason_the_backend_does_not_know_is_recorded_as_a_device_error_never_shown_raw(db_session):
    assert device_reason("<script>alert(1)</script>") == "device_error"
    assert device_reason("made_up_code") == "device_error"
    assert device_reason(None) == "device_error"
    assert device_reason("Unknown_Device") == "unknown_device"
    cmd, proposal = await sent_command(db_session)
    await record_device_result(db_session, ack(cmd, "rejected", reason="Totally custom text"))
    assert json.loads((await reload(db_session, proposal)).reasons_json) == ["device_error"]


# --- idempotency and ordering ---------------------------------------------------------------------


async def test_a_duplicate_ack_changes_nothing(db_session):
    cmd, proposal = await sent_command(db_session)
    first = await record_device_result(db_session, ack(cmd))
    second = await record_device_result(db_session, ack(cmd))

    assert first["status"] == "applied" and second["status"] == "duplicate"
    assert len(await overrides(db_session, cmd.command_id)) == 1
    assert (await events(db_session, proposal.id)).count("applied") == 1
    assert LATE_RESULT not in await events(db_session, proposal.id)


async def test_a_duplicate_failure_ack_notifies_once(db_session):
    cmd, proposal = await sent_command(db_session)
    await record_device_result(db_session, ack(cmd, "rejected", reason="unknown_device"))
    again = await record_device_result(db_session, ack(cmd, "rejected", reason="unknown_device"))
    assert again["status"] == "duplicate"
    assert len(await notes(db_session, proposal.id)) == 1


@pytest.mark.parametrize("ended", [states.CANCELLED, states.EXPIRED, states.FAILED])
async def test_a_late_applied_ack_never_resurrects_an_ended_proposal(db_session, ended):
    cmd, proposal = await sent_command(db_session, status=ended)

    first = await record_device_result(db_session, ack(cmd))
    second = await record_device_result(db_session, ack(cmd))

    assert first["status"] == second["status"] == "late"
    assert (await reload(db_session, proposal)).status == ended
    assert await overrides(db_session, cmd.command_id) == [], "no override for a command the app reports as not applied"
    assert (await events(db_session, proposal.id)).count(LATE_RESULT) == 1, "the evidence is kept once"
    assert "applied" not in await events(db_session, proposal.id)


async def test_an_applied_ack_after_the_timeout_corrects_the_record_and_tells_the_user(db_session):
    """The device is running: the app must not keep saying "failed"."""
    cmd, proposal = await sent_command(db_session, sent_ago=TIMEOUT + 5)
    assert await fail_unconfirmed(db_session, timeout_seconds=TIMEOUT) == 1

    result = await record_device_result(db_session, ack(cmd))
    again = await record_device_result(db_session, ack(cmd))

    assert result["status"] == "applied_late" and again["status"] == "duplicate"
    proposal = await reload(db_session, proposal)
    assert proposal.status == states.APPLIED and json.loads(proposal.reasons_json) == []
    assert len(await overrides(db_session, cmd.command_id)) == 1
    assert (await events(db_session, proposal.id)).count("applied_late") == 1
    kinds = [n.kind for n in await notes(db_session, proposal.id)]
    assert kinds.count("device_command_applied_late") == 1, "the user is told the device is on after all"


async def test_a_rejection_after_the_timeout_changes_nothing(db_session):
    cmd, proposal = await sent_command(db_session, sent_ago=TIMEOUT + 5)
    assert await fail_unconfirmed(db_session, timeout_seconds=TIMEOUT) == 1

    result = await record_device_result(db_session, ack(cmd, "rejected", reason="unknown_device"))

    assert result["status"] == "duplicate", "the device agrees it did not apply: nothing to correct"
    proposal = await reload(db_session, proposal)
    assert proposal.status == states.FAILED and json.loads(proposal.reasons_json) == [NO_CONFIRMATION]
    assert await overrides(db_session, cmd.command_id) == []


@pytest.mark.parametrize(
    "change",
    [
        {"household_id": "home_someone_else"},
        {"device": "ev_charger"},
        {"status": "maybe"},
        {"command_id": ""},
        {"command_id": "not_a_known_command"},
    ],
)
async def test_an_ack_that_does_not_match_its_command_decides_nothing(db_session, change):
    cmd, proposal = await sent_command(db_session)
    result = await record_device_result(db_session, {**ack(cmd), **change})
    assert result["status"] in {"mismatch", "invalid", "unknown_command"}
    assert (await reload(db_session, proposal)).status == states.QUEUED
    assert await overrides(db_session, cmd.command_id) == []


# --- no answer is a failure -------------------------------------------------------------------------


async def test_a_command_the_device_never_answers_fails_after_the_timeout(db_session):
    late_cmd, late = await sent_command(db_session, sent_ago=TIMEOUT + 1)
    fresh_cmd, fresh = await sent_command(db_session, sent_ago=TIMEOUT - 5)

    assert await fail_unconfirmed(db_session, timeout_seconds=TIMEOUT) == 1

    late = await reload(db_session, late)
    assert late.status == states.FAILED and json.loads(late.reasons_json) == [NO_CONFIRMATION]
    assert "did not confirm the command in time" in _from_row(late, []).message
    [note] = await notes(db_session, late.id)
    assert note.kind == "device_command_failed" and "did not confirm" in note.body
    assert (await events(db_session, late.id)).count("failed") == 1
    assert (await reload(db_session, fresh)).status == states.QUEUED, "still inside its window"
    assert await fail_unconfirmed(db_session, timeout_seconds=TIMEOUT) == 0, "a second sweep does nothing"


async def test_the_timeout_does_not_touch_a_command_still_waiting_in_the_outbox(db_session):
    cmd, proposal = await sent_command(db_session, sent_ago=TIMEOUT * 10)
    row = await row_of(db_session, cmd.command_id)
    row.status, row.sent_at = PENDING, None  # never sent: the relay retries or drops it, with its own reason
    await db_session.flush()
    assert await fail_unconfirmed(db_session, timeout_seconds=TIMEOUT) == 0
    assert (await reload(db_session, proposal)).status == states.QUEUED


async def test_the_timeout_ignores_proposals_that_already_ended(db_session):
    _, applied = await sent_command(db_session, status=states.APPLIED, sent_ago=TIMEOUT * 10)
    _, cancelled = await sent_command(db_session, status=states.CANCELLED, sent_ago=TIMEOUT * 10)
    assert await fail_unconfirmed(db_session, timeout_seconds=TIMEOUT) == 0
    assert (await reload(db_session, applied)).status == states.APPLIED
    assert (await reload(db_session, cancelled)).status == states.CANCELLED


async def test_without_an_outbox_row_the_timeout_counts_from_when_it_was_queued(db_session):
    user = await make_user(db_session)
    cmd = command(user_id=user.id)
    proposal = await queued_proposal(db_session, user, cmd)  # the inline path (outbox off) writes no row
    proposal.updated_at = _now() - timedelta(seconds=TIMEOUT + 1)
    await db_session.flush()
    assert await db_session.scalar(select(func.count()).select_from(DeviceCommandOutbox)) == 0
    assert await fail_unconfirmed(db_session, timeout_seconds=TIMEOUT) == 1
    assert (await reload(db_session, proposal)).status == states.FAILED


# --- the worker: device mode by default, the static rule only when asked for ---------------------------------------


def session_factory(db):
    class Scoped:
        def __init__(self, session):
            self._session = session

        def __getattr__(self, name):
            return getattr(self._session, name)

        async def commit(self):  # the test transaction is rolled back at the end
            await self._session.flush()

    @asynccontextmanager
    async def factory():
        yield Scoped(db)

    return factory


def test_device_mode_is_the_default():
    assert Settings().DEVICE_COMMAND_RESULT_MODE == "device"
    assert Settings().DEVICE_COMMAND_ACK_TIMEOUT_SECONDS == 30
    with pytest.raises(ValueError):
        Settings(DEVICE_COMMAND_RESULT_MODE="maybe")


def command_body(cmd) -> bytes:
    return json.dumps({"command_id": cmd.command_id, "household_id": cmd.household_id, "user_id": cmd.user_id,
                       "device": cmd.device, "command": cmd.command, "duration_minutes": 30, "power_kw": 2.0}).encode()


async def test_in_device_mode_the_command_itself_decides_nothing(db_session):
    cmd, proposal = await sent_command(db_session)
    assert await worker.handle_command(command_body(cmd), mode="device", session_factory=session_factory(db_session)) is None
    assert (await reload(db_session, proposal)).status == states.QUEUED
    assert await overrides(db_session, cmd.command_id) == []


async def test_in_virtual_mode_the_static_rule_still_applies_the_command(db_session):
    cmd, proposal = await sent_command(db_session)
    result = await worker.handle_command(command_body(cmd), mode="virtual", session_factory=session_factory(db_session))
    assert result["applied"] is True and result["status"] == "virtual_applied"
    assert (await reload(db_session, proposal)).status == states.APPLIED


async def test_the_worker_records_an_ack_and_ignores_garbage(db_session):
    cmd, proposal = await sent_command(db_session)
    factory = session_factory(db_session)
    assert await worker.handle_result(b"not json", session_factory=factory) is None
    assert await worker.handle_result(b"[1, 2]", session_factory=factory) is None
    result = await worker.handle_result(json.dumps(ack(cmd, "rejected", reason="not_controllable")).encode(), session_factory=factory)
    assert result["status"] == "failed"
    assert (await reload(db_session, proposal)).status == states.FAILED


async def test_the_sweeper_keeps_going_after_a_failed_pass_and_stops_on_request(db_session):
    import asyncio

    cmd, proposal = await sent_command(db_session, sent_ago=TIMEOUT + 1)
    calls = {"n": 0}
    real = session_factory(db_session)
    stop = asyncio.Event()

    @asynccontextmanager
    async def flaky():
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("database blip")
        async with real() as session:
            yield session
        stop.set()

    await asyncio.wait_for(worker.run_sweeper(stop, interval=0.01, timeout_seconds=TIMEOUT, session_factory=flaky), timeout=5)
    assert calls["n"] >= 2
    assert (await reload(db_session, proposal)).status == states.FAILED
