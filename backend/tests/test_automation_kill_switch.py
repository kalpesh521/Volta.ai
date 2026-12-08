"""
The per-home automation kill switch, stale-proposal expiry, and the "spare solar" metrics a rule uses on each system type.

The promise under test: once the owner pauses automation for a home, no rule of that home acts, no device action can be
proposed or confirmed for it, waiting confirmations are cancelled, and queued commands are not sent. Resuming restores it.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.agents_platform.agents.device_action import states
from app.agents_platform.agents.device_action.models import ActionAuditEvent, ActionProposal
from app.agents_platform.automation import make_reading
from app.agents_platform.automation.home_settings import AutomationSettingsService, is_home_paused
from app.agents_platform.automation.metrics import read_metric
from app.agents_platform.automation.models import AutomationHomeSettings, AutomationRuleDef
from app.agents_platform.automation.service import EXPIRED_REASON, AutomationLimitError, expire_stale_pending
from app.agents_platform.automation.validation import RuleValidationError, ValidationContext, validate_rule
from app.workers.automation import expire_pending_once
from app.agents_platform.agents.device_action.deps import get_command_publisher
from app.agents_platform.agents.device_action.publisher import RecordingPublisher
from app.core.config import settings
from main import app
from tests.test_action_confirmation import _confirm, _proposal
from tests.test_automation_service import (
    HOME,
    OTHER_HOME,
    T0,
    active,
    executor,
    make_user,
    notifications,
    propose,
    service,
)
from tests.test_automation_worker import scope_of
from tests.test_device_outbox import FlakyTransport, accepted, row_of

SETTINGS = "/v2/assistant/automation-settings"


@pytest.fixture
def publisher(monkeypatch) -> RecordingPublisher:
    """Device control on, commands recorded instead of sent (as in test_action_confirmation)."""
    recorder = RecordingPublisher()
    app.dependency_overrides[get_command_publisher] = lambda: recorder
    monkeypatch.setattr(settings, "DEVICE_CONTROL_ENABLED", True)
    monkeypatch.setattr(settings, "DEVICE_KILL_SWITCH", False)
    yield recorder
    app.dependency_overrides.pop(get_command_publisher, None)


async def pause(db, user, home=HOME, paused=True):
    return await AutomationSettingsService(db, clock=lambda: T0).set_paused(household_id=home, user_id=user.id, paused=paused)


# --- the executor -------------------------------------------------------------------------------------


async def test_a_paused_home_evaluates_no_rule_and_resuming_brings_them_back(db_session):
    user = await make_user(db_session)
    await active(db_session, user)
    ex = executor()
    await pause(db_session, user)

    stopped = await ex.process(db_session, HOME, make_reading(T0, soc_percent=5.0), T0)

    assert stopped.home_paused and stopped.evaluated == 0 and stopped.fired == 0
    assert await notifications(db_session, "low_battery") == []

    await pause(db_session, user, paused=False)
    later = T0 + timedelta(minutes=1)
    resumed = await ex.process(db_session, HOME, make_reading(later, soc_percent=5.0), later)
    assert not resumed.home_paused and resumed.fired == 1
    assert len(await notifications(db_session, "low_battery")) == 1


async def test_a_pause_is_not_outrun_by_the_rule_cache(db_session):
    user = await make_user(db_session)
    await active(db_session, user)
    ex = executor(cache_seconds=3600)
    await ex.process(db_session, HOME, make_reading(T0, soc_percent=80.0), T0)  # rules now cached for an hour
    await pause(db_session, user)

    later = T0 + timedelta(seconds=30)
    result = await ex.process(db_session, HOME, make_reading(later, soc_percent=5.0), later)

    assert result.home_paused and result.fired == 0
    assert await notifications(db_session, "low_battery") == []
    row = (await db_session.execute(select(AutomationRuleDef))).scalar_one()
    assert row.fire_count == 0 and row.last_fired_at is None, "a dropped firing is not recorded as one"


async def test_pausing_one_home_leaves_another_running(db_session):
    user = await make_user(db_session)
    await active(db_session, user, home=OTHER_HOME)
    await pause(db_session, user, home=HOME)

    result = await executor().process(db_session, OTHER_HOME, make_reading(T0, soc_percent=5.0), T0)

    assert result.fired == 1 and not await is_home_paused(db_session, OTHER_HOME)


# --- settings service ---------------------------------------------------------------------------------


async def test_pausing_records_who_and_when_and_a_second_pause_keeps_the_first(db_session):
    user, other = await make_user(db_session), await make_user(db_session)
    first = await pause(db_session, user)
    again = await AutomationSettingsService(db_session, clock=lambda: T0 + timedelta(hours=1)).set_paused(
        household_id=HOME, user_id=other.id, paused=True
    )
    assert first.paused and first.paused_at == T0 and first.paused_by == user.id
    assert again.paused_at == T0 and again.paused_by == user.id

    resumed = await pause(db_session, user, paused=False)
    assert not resumed.paused and resumed.paused_at is None and resumed.paused_by is None
    assert not await is_home_paused(db_session, HOME)


async def test_pausing_cancels_only_this_homes_waiting_confirmations_and_audits_them(db_session):
    user = await make_user(db_session)
    rows = [
        ActionProposal(id="waiting", user_id=user.id, household_id=HOME, question="q", status="awaiting_confirmation", expires_at=T0),
        ActionProposal(id="queued", user_id=user.id, household_id=HOME, question="q", status="queued"),
        ActionProposal(id="elsewhere", user_id=user.id, household_id=OTHER_HOME, question="q", status="awaiting_confirmation"),
    ]
    db_session.add_all(rows)
    await db_session.flush()

    out = await pause(db_session, user)

    assert out.cancelled_confirmations == 1
    statuses = {p.id: p.status for p in (await db_session.execute(select(ActionProposal))).scalars()}
    assert statuses == {"waiting": "cancelled", "queued": "queued", "elsewhere": "awaiting_confirmation"}
    audit = (await db_session.execute(select(ActionAuditEvent).where(ActionAuditEvent.proposal_id == "waiting"))).scalars().all()
    assert [a.event for a in audit] == ["cancelled"] and "automation_paused" in audit[0].reasons_json


# --- the outbox ---------------------------------------------------------------------------------------


async def test_a_command_queued_before_the_pause_is_blocked_at_delivery(db_session):
    transport = FlakyTransport()
    relay, cmd, proposal = await accepted(db_session, transport)
    db_session.add(AutomationHomeSettings(household_id=cmd.household_id, paused=True))
    await db_session.flush()

    result = await relay.dispatch(db_session)

    assert result.blocked == 1 and transport.sent == []
    row = await row_of(db_session, cmd.command_id)
    assert row.status == "blocked" and row.last_error == "automation_paused"
    assert (await db_session.get(ActionProposal, proposal.id)).status == states.FAILED


# --- over HTTP: proposals and confirmations -----------------------------------------------------------


async def test_settings_default_to_running_and_only_the_owner_can_change_them(client, publisher):
    headers, _ = await _proposal(client, "ks-owner@example.com")
    stranger = await auth_header_for_other_user(client)
    home_id = (await client.get(SETTINGS, headers=headers)).json()["household_id"]

    assert (await client.get(SETTINGS, headers=headers)).json()["paused"] is False
    denied = await client.put(SETTINGS, params={"household_id": home_id}, json={"paused": True}, headers=stranger)
    assert denied.status_code == 404
    assert (await client.get(SETTINGS, headers=headers)).json()["paused"] is False


async def test_pausing_cancels_the_waiting_confirmation_refuses_new_ones_and_resuming_restores(client, publisher):
    headers, body = await _proposal(client, "ks-flow@example.com")

    paused = await client.put(SETTINGS, json={"paused": True}, headers=headers)
    assert paused.status_code == 200 and paused.json()["paused"] is True and paused.json()["cancelled_confirmations"] == 1
    assert paused.json()["paused_at"]

    late = await client.post(_confirm(body["proposal_id"]), json={"confirmed": True}, headers=headers)
    assert late.status_code == 409 and publisher.commands == []

    refused = await client.post("/assistant/actions/propose", json={"question": "Run the water heater now."}, headers=headers)
    assert refused.status_code == 200
    assert refused.json()["status"] == "rejected" and refused.json()["reasons"] == ["automation_paused"]
    assert "paused" in refused.json()["message"].lower()

    assert (await client.put(SETTINGS, json={"paused": False}, headers=headers)).json()["paused"] is False
    again = await client.post("/assistant/actions/propose", json={"question": "Run the water heater now."}, headers=headers)
    assert again.json()["status"] == "awaiting_confirmation"
    confirmed = await client.post(_confirm(again.json()["proposal_id"]), json={"confirmed": True}, headers=headers)
    assert confirmed.json()["status"] in {"queued", "applied"}


async def test_a_confirmation_that_slipped_past_the_cancel_is_still_refused(client, db_session, publisher):
    headers, body = await _proposal(client, "ks-race@example.com")
    home_id = (await client.get(SETTINGS, headers=headers)).json()["household_id"]
    db_session.add(AutomationHomeSettings(household_id=home_id, paused=True))  # paused without the cancel sweep
    await db_session.flush()

    response = await client.post(_confirm(body["proposal_id"]), json={"confirmed": True}, headers=headers)

    assert response.status_code == 409 and response.json()["error"]["code"] == "automation_paused"
    assert publisher.commands == []


async def auth_header_for_other_user(client) -> dict[str, str]:
    from tests.assistant_helpers import auth_headers
    from tests.onboarding_helpers import complete_hybrid_onboarding

    headers = await auth_headers(client, "ks-stranger@example.com")
    await complete_hybrid_onboarding(client, headers)
    return headers


# --- expiring abandoned proposals ---------------------------------------------------------------------


async def test_a_proposal_nobody_approved_for_a_day_expires_and_frees_its_pending_slot(db_session):
    user = await make_user(db_session)
    old = await propose(db_session, user, svc=service(db_session, max_pending=1))
    active_rule = await active(db_session, user, _rule("still-on"))
    with pytest.raises(AutomationLimitError):
        await propose(db_session, user, _rule("blocked"), svc=service(db_session, max_pending=1))

    expired = await expire_stale_pending(db_session, now=datetime.now(timezone.utc) + timedelta(hours=25))

    assert expired == 1
    row = await db_session.get(AutomationRuleDef, old.id)
    assert row.status == "rejected" and row.pause_reason == EXPIRED_REASON
    assert (await db_session.get(AutomationRuleDef, active_rule.id)).status == "active"
    assert (await propose(db_session, user, _rule("now-fits"), svc=service(db_session, max_pending=1))).status == "pending_approval"


async def test_a_proposal_younger_than_a_day_is_kept(db_session):
    user = await make_user(db_session)
    await propose(db_session, user)
    assert await expire_stale_pending(db_session, now=datetime.now(timezone.utc) + timedelta(hours=23)) == 0


async def test_rejected_rules_do_not_count_against_the_rule_limit(db_session):
    user = await make_user(db_session)
    first = await propose(db_session, user, svc=service(db_session, max_rules=1))
    await service(db_session).reject(user_id=user.id, household_id=HOME, automation_id=first.id)
    assert (await propose(db_session, user, _rule("second"), svc=service(db_session, max_rules=1))).status == "pending_approval"


async def test_the_worker_sweep_expires_and_survives_a_failure(db_session):
    user = await make_user(db_session)
    out = await propose(db_session, user)
    row = await db_session.get(AutomationRuleDef, out.id)
    row.created_at = row.created_at - timedelta(days=30)
    await db_session.flush()

    assert await expire_pending_once(scope_of(db_session)) == 1

    def broken():
        raise RuntimeError("database down")

    assert await expire_pending_once(broken) == 0


def _rule(rule_id: str) -> dict:
    from tests.test_automation_service import low_battery

    return low_battery(rule_id)


# --- validation by system type ------------------------------------------------------------------------

ON_GRID = ValidationContext(battery_present=False)
HYBRID = ValidationContext(battery_present=True)


def _surplus_rule(*conditions: dict) -> dict:
    trigger = conditions[0] if len(conditions) == 1 else {"kind": "all", "conditions": list(conditions)}
    return {
        "dsl_version": "1.0", "id": "surplus", "name": "Surplus", "trigger": trigger, "for_seconds": 300,
        "cooldown_seconds": 3600, "actions": [{"kind": "notify", "channel": "app", "template": "rule_triggered", "params": {}}],
    }


def _cmp(metric: str, op: str, value: float) -> dict:
    return {"kind": "compare", "metric": metric, "op": op, "value": value}


def _codes(raw: dict, ctx: ValidationContext) -> list[str]:
    with pytest.raises(RuleValidationError) as caught:
        validate_rule(raw, ctx)
    return caught.value.codes


def test_an_on_grid_home_cannot_use_battery_metrics_but_can_use_grid_export():
    assert "metric_unavailable" in _codes(_surplus_rule(_cmp("battery.soc_percent", ">", 80)), ON_GRID)
    assert "metric_unavailable" in _codes(_surplus_rule(_cmp("surplus.export_and_charge_kw", ">=", 2)), ON_GRID)
    assert validate_rule(_surplus_rule(_cmp("grid.export_kw", ">=", 2)), ON_GRID)


def test_a_hybrid_home_can_use_export_plus_charge_with_a_battery_floor():
    rule = _surplus_rule(_cmp("surplus.export_and_charge_kw", ">=", 2), _cmp("battery.soc_percent", ">=", 30))
    assert validate_rule(rule, HYBRID)


def test_an_off_grid_home_can_use_solar_minus_load():
    rule = _surplus_rule(_cmp("surplus.solar_minus_load_kw", ">=", 2), _cmp("battery.soc_percent", ">=", 40))
    assert validate_rule(rule, HYBRID)
    assert "threshold_out_of_range" in _codes(_surplus_rule(_cmp("surplus.solar_minus_load_kw", ">=", 80)), HYBRID)


def test_the_spare_solar_metrics_read_from_the_reading_and_are_unknown_when_a_part_is():
    reading = make_reading(T0, solar_kw=4.0, load_kw=1.5, grid_export_kw=1.0, battery_charge_kw=1.5)
    assert read_metric("surplus.export_and_charge_kw", reading, T0) == pytest.approx(2.5)
    assert read_metric("surplus.solar_minus_load_kw", reading, T0) == pytest.approx(2.5)
    assert read_metric("surplus.solar_minus_load_kw", make_reading(T0, solar_kw=0.5, load_kw=2.0), T0) == pytest.approx(-1.5)
    assert read_metric("surplus.export_and_charge_kw", make_reading(T0, grid_export_kw=1.0), T0) is None
    assert read_metric("surplus.solar_minus_load_kw", make_reading(T0, solar_kw=3.0), T0) is None
