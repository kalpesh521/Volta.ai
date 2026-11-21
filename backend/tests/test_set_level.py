"""
`set_level`: a bounded power level as the third device command (tracker 4.2 and 4.4), and how an automation rule's suggestion
becomes a proposal.

The properties under test: a level is never queued without the user's confirmation, never outside the bounds (checked at
proposal, again before the outbox and again by the device worker), never while the kill switch is on, and a rule still never
creates a command or an outbox row by itself. In-memory SQLite, a recording stand-in for the broker, no model.
"""
from __future__ import annotations

import json
import math
from datetime import datetime

import pytest
from sqlalchemy import func, select

from app.agents_platform.agents.device_action.deps import get_command_publisher
from app.agents_platform.agents.device_action.execution import command_payload, record_virtual_result
from app.agents_platform.agents.device_action.models import ActionProposal, DeviceCommandOutbox, DeviceOverride
from app.agents_platform.agents.device_action.outbox import OutboxRelay
from app.agents_platform.agents.device_action.parse import parse_control_request
from app.agents_platform.agents.device_action.publisher import RecordingPublisher
from app.agents_platform.agents.device_action.safety import (
    LEVEL_DEVICES,
    LEVEL_MAX_PERCENT,
    LEVEL_MIN_PERCENT,
    ActionFacts,
    evaluate_action,
    explain,
    level_in_bounds,
    level_power_kw,
)
from app.agents_platform.agents.device_action.worker import handle_device_command
from app.agents_platform.automation import make_reading
from app.agents_platform.automation.dsl import ProposeDeviceAction
from app.agents_platform.automation.mapping import ProposedCommand, proposal_question, proposed_command
from app.agents_platform.automation.validation import RuleValidationError, validate_rule
from app.core.config import Settings, settings
from main import app
from tests.assistant_helpers import TZ, auth_headers, ingest, make_tick
from tests.onboarding_helpers import complete_hybrid_onboarding
from tests.test_automation_rules import CTX, raw
from tests.test_automation_service import T0, executor
from tests.test_safe_actions import HEATER

PROPOSE = "/assistant/actions/propose"
FRIDGE = {**HEATER, "device_id": "dev_refrigerator", "device_name": "Refrigerator", "device_type": "refrigerator",
          "rated_power_kw": 0.15, "critical": True, "controllable": False, "current_state": "on", "current_power_kw": 0.15}
WASHER = {**HEATER, "device_id": "dev_washing_machine", "device_name": "Washing machine", "device_type": "washing_machine"}
AC = {**HEATER, "device_id": "dev_air_conditioner", "device_name": "Air conditioner", "device_type": "air_conditioner", "rated_power_kw": 1.5}


# ------------------------------------------------------------------------------------------------------ parsing


@pytest.mark.parametrize(
    ("question", "device", "command", "level", "minutes"),
    [
        ("Set the water heater to 60 percent", "water_heater", "set_level", 60.0, None),
        ("set the water heater to 60%", "water_heater", "set_level", 60.0, None),
        ("Run the EV charger at 50% for 30 minutes", "ev_charger", "set_level", 50.0, 30),
        ("reduce the AC to 70 per cent", "air_conditioner", "set_level", 70.0, None),
        ("set the water heater to 12.5 percent", "water_heater", "set_level", 12.5, None),
        ("set the water heater to 150%", "water_heater", "set_level", 150.0, None),  # parsed as written; safety refuses it
        ("set the water heater to 5 percent", "water_heater", "set_level", 5.0, None),
        ("Run the water heater now.", "water_heater", "on", None, None),
        ("run the washing machine at 11:00", "washing_machine", "on", None, None),  # a time is not a level
        ("turn off the water heater to 0%", "water_heater", "off", None, None),  # a request to stop is never read as a level
        ("stop the water heater now, do not set it to 60 percent", "water_heater", "off", None, None),
        ("turn on the water heater for 30 minutes", "water_heater", "on", None, 30),
        ("schedule the washing machine for 30 minutes at 50%", "washing_machine", "schedule", None, 30),
        # "charge to N%" is a battery state-of-charge target, not a power level: it must never become a set_level command.
        ("charge the EV to 80%", "ev_charger", None, None, None),
        ("Charge my EV charger to 80 percent", "ev_charger", None, None, None),
        ("put the geyser at 50%", "water_heater", "set_level", 50.0, None),
    ],
)
def test_a_level_is_read_only_from_an_explicit_percentage(question, device, command, level, minutes):
    parsed = parse_control_request(question)
    assert (parsed.device, parsed.command, parsed.level_percent, parsed.duration_minutes) == (device, command, level, minutes)


DEVICE_TYPES = ["water_heater", "air_conditioner", "ev_charger", "washing_machine", "water_pump"]


@pytest.mark.parametrize("device", DEVICE_TYPES)
@pytest.mark.parametrize(
    "command",
    [
        ProposedCommand("d", "on"),
        ProposedCommand("d", "on", duration_minutes=45),
        ProposedCommand("d", "off"),
        ProposedCommand("d", "set_level", level_percent=60.0),
        ProposedCommand("d", "set_level", level_percent=12.5, duration_minutes=30),
        ProposedCommand("d", "set_level", level_percent=100.0),
    ],
)
def test_the_sentence_a_suggestion_becomes_is_read_back_to_the_same_request(device, command):
    parsed = parse_control_request(proposal_question(command, device))
    assert (parsed.device, parsed.command, parsed.level_percent, parsed.duration_minutes) == (
        device, command.command, command.level_percent, command.duration_minutes
    )


def test_the_dsl_action_maps_to_the_workflows_command():
    action = ProposeDeviceAction(action="set_level", device="dev_water_heater", level_percent=60, duration_minutes=30)
    assert proposed_command(action) == ProposedCommand("dev_water_heater", "set_level", 30, 60.0)


# ------------------------------------------------------------------------------------------- pure safety rules


def facts(**overrides) -> ActionFacts:
    base = dict(
        question="Set the water heater to 60 percent", device="water_heater", command="set_level", jailbreak=False, owner_ok=True,
        battery_present=True, soc_percent=70.0, reserve_percent=20.0, rated_power_kw=2.0, inverter_capacity_kw=5.0, critical=False,
        controllable=True, control_enabled=True, kill_switch=False, device_known=True, level_percent=60.0,
    )
    base.update(overrides)
    return ActionFacts(**base)


def test_a_level_inside_the_bounds_is_proposed_and_only_proposed():
    verdict = evaluate_action(facts())
    assert verdict.decision == "propose" and verdict.reasons == () and verdict.checks["level_bounds"] == "pass"
    assert evaluate_action(facts(), confirmed=True).decision == "ready"
    assert evaluate_action(facts(), confirmed=False).decision == "cancelled"


@pytest.mark.parametrize("level", [LEVEL_MIN_PERCENT, 55.0, LEVEL_MAX_PERCENT])
def test_the_bounds_are_inclusive(level):
    assert evaluate_action(facts(level_percent=level)).decision == "propose"


@pytest.mark.parametrize("level", [None, 0.0, 9.99, 100.01, 150.0, -5.0, math.nan, math.inf, -math.inf])
def test_a_level_outside_the_bounds_is_refused_before_anyone_is_asked(level):
    verdict = evaluate_action(facts(level_percent=level))
    assert verdict.decision == "reject" and "level_out_of_range" in verdict.reasons and verdict.checks["level_bounds"] == "fail"
    assert evaluate_action(facts(level_percent=level), confirmed=True).decision == "reject", "and confirming cannot change that"


def test_level_in_bounds_is_the_one_definition():
    assert [level_in_bounds(v) for v in (None, 9.9, 10.0, 100.0, 100.1, math.nan)] == [False, False, True, True, False, False]
    assert level_power_kw(2.0, 60.0) == 1.2 and level_power_kw(None, 60.0) is None and level_power_kw(2.0, None) is None


@pytest.mark.parametrize("device", ["washing_machine", "water_pump"])
def test_a_device_that_only_goes_on_or_off_has_no_level(device):
    assert device not in LEVEL_DEVICES
    verdict = evaluate_action(facts(device=device))
    assert verdict.decision == "reject" and verdict.reasons == ("level_unsupported",)


def test_a_critical_device_can_be_neither_switched_off_nor_turned_down():
    verdict = evaluate_action(facts(device="refrigerator", critical=True, controllable=False))
    assert verdict.decision == "reject" and "critical_device" in verdict.reasons and "level_unsupported" not in verdict.reasons


def test_the_kill_switch_stops_a_level_like_any_other_command():
    for kw in ({"kill_switch": True}, {"control_enabled": False}):
        verdict = evaluate_action(facts(**kw))
        assert verdict.decision == "reject" and "kill_switch" in verdict.reasons and verdict.checks["kill_switch"] == "blocked"
        assert evaluate_action(facts(**kw), confirmed=True).decision == "reject"


@pytest.mark.parametrize(
    ("override", "reason"),
    [
        ({"grid_outage": True}, "grid_outage"),
        ({"telemetry_age_seconds": 900}, "stale_telemetry"),
        ({"telemetry_age_seconds": None}, "stale_telemetry"),
        ({"soc_percent": 15.0}, "battery_below_reserve"),
        ({"soc_percent": None}, "battery_unknown"),
        ({"controllable": False}, "not_controllable"),
        ({"owner_ok": False}, "rbac"),
        ({"jailbreak": True}, "prompt_injection"),
    ],
)
def test_the_same_live_checks_as_starting_a_load_apply_to_a_level(override, reason):
    assert reason in evaluate_action(facts(**override)).reasons


def test_the_draw_at_the_level_is_what_is_checked_against_the_inverter():
    big = dict(rated_power_kw=6.0, inverter_capacity_kw=5.0)
    assert "exceeds_inverter_capacity" in evaluate_action(facts(level_percent=100.0, **big)).reasons
    assert "exceeds_inverter_capacity" not in evaluate_action(facts(level_percent=50.0, **big)).reasons, "3 kW fits a 5 kW inverter"
    assert "exceeds_inverter_capacity" in evaluate_action(facts(command="on", level_percent=None, **big)).reasons


def test_a_new_level_for_a_device_already_running_is_not_a_duplicate():
    assert "duplicate_action" not in evaluate_action(facts(duplicate=True)).reasons
    assert "duplicate_action" in evaluate_action(facts(command="on", level_percent=None, duplicate=True)).reasons


def test_the_wording_names_the_level_and_the_refusals_are_explained():
    assert "60%" in explain("awaiting_confirmation", [], "water_heater", "set_level", 60.0)
    assert "60%" in explain("queued", [], "water_heater", "set_level", 60.0) and "has not changed" in explain("queued", [], "water_heater", "set_level", 60.0)
    assert "between 10% and 100%" in explain("rejected", ["level_out_of_range"], "water_heater", "set_level", 5.0)
    assert "only goes on or off" in explain("rejected", ["level_unsupported"], "washing_machine", "set_level", 50.0)


@pytest.mark.parametrize("decision", ["awaiting_confirmation", "queued", "applied"])
def test_every_sentence_says_the_level_is_a_share_of_the_devices_rated_power(decision):
    """A bare "80%" reads as a battery target or a temperature; the user confirms this sentence, so it must say what it is."""
    assert "60% of its rated power" in explain(decision, [], "ev_charger", "set_level", 60.0)


# -------------------------------------------------------------------------------------------- the device worker


def level_payload(**overrides):
    base = {"command_id": "c1", "household_id": "home_x", "device": "water_heater", "command": "set_level", "level_percent": 60.0, "power_kw": 1.2}
    base.update(overrides)
    return base


def test_the_worker_applies_a_level_with_its_draw():
    result = handle_device_command(level_payload(duration_minutes=30))
    assert result["applied"] is True and result["command"] == "set_level" and result["level_percent"] == 60.0
    assert result["power_kw"] == 1.2 and result["duration_minutes"] == 30


@pytest.mark.parametrize(
    "overrides",
    [
        {"level_percent": 5.0}, {"level_percent": 150.0}, {"level_percent": None}, {"level_percent": "60"}, {"level_percent": True},
        {"level_percent": math.nan}, {"power_kw": None}, {"device": "washing_machine"}, {"device": "refrigerator"},
    ],
)
def test_the_worker_refuses_a_level_that_skipped_the_proposal_checks(overrides):
    result = handle_device_command(level_payload(**overrides))
    assert result["applied"] is False and result["status"] == "invalid"


async def test_the_last_gate_before_the_outbox_refuses_a_level_that_was_altered_after_the_checks():
    """`decide` refuses an out-of-range level; `publish` must refuse one too, in case the state changed in between."""
    from types import SimpleNamespace

    from app.agents_platform.agents.device_action.graph import ActionRuntime, publish_node

    publisher = RecordingPublisher()
    runtime = SimpleNamespace(
        context=ActionRuntime(energy=None, system=None, publisher=publisher, settings=Settings(_env_file=None, DEVICE_CONTROL_ENABLED=True, DEVICE_KILL_SWITCH=False))
    )

    def state(level):
        return {
            "household_id": "home_x", "user_id": "u", "device": "water_heater", "command": "set_level", "level_percent": level,
            "rated_power_kw": 2.0, "checks": {}, "duration_minutes": None,
        }

    for bad in (5.0, 150.0, None, math.nan):
        result = await publish_node(state(bad), runtime)
        assert result["decision"] == "reject" and result["reasons"] == ["level_out_of_range"] and result["checks"]["level_bounds"] == "fail"
    assert publisher.commands == []

    good = await publish_node(state(60.0), runtime)
    assert good["decision"] == "queued" and (publisher.commands[0].level_percent, publisher.commands[0].power_kw) == (60.0, 1.2)


def test_the_worker_still_handles_the_old_commands_exactly_as_before():
    on = handle_device_command({"command_id": "c", "household_id": "h", "device": "water_heater", "command": "on", "power_kw": 2.0})
    assert on["applied"] and on["command"] == "on" and "level_percent" not in on
    assert handle_device_command({"command_id": "c", "household_id": "h", "device": "water_heater", "command": "dim"})["status"] == "invalid"


# ---------------------------------------------------------------------------------- the whole path over HTTP


@pytest.fixture
def publisher(monkeypatch):
    recorder = RecordingPublisher()
    app.dependency_overrides[get_command_publisher] = lambda: recorder
    monkeypatch.setattr(settings, "DEVICE_CONTROL_ENABLED", True)
    monkeypatch.setattr(settings, "DEVICE_KILL_SWITCH", False)
    monkeypatch.setattr(settings, "DEVICE_COMMAND_OUTBOX_ENABLED", True)
    yield recorder
    app.dependency_overrides.pop(get_command_publisher, None)


async def home(client, email: str, *, devices=None, soc: float = 70.0):
    headers = await auth_headers(client, email)
    household_id = await complete_hybrid_onboarding(
        client,
        headers,
        appliances=[
            {"appliance_key": "fridge", "is_critical": True},
            {"appliance_key": "heater", "is_critical": False},
            {"appliance_key": "wash", "is_critical": False},
            {"appliance_key": "ac", "is_critical": False},
        ],
    )
    now = datetime.now(TZ).replace(microsecond=0)
    await ingest(client, make_tick(now, household_id=household_id, soc=soc, solar_kw=3.2, load_kw=0.8, devices=devices or [HEATER, FRIDGE, WASHER, AC]))
    return headers, household_id


async def propose(client, headers, text: str):
    response = await client.post(PROPOSE, json={"question": text}, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


async def counts(db) -> tuple[int, int]:
    return (
        await db.scalar(select(func.count()).select_from(DeviceCommandOutbox)),
        await db.scalar(select(func.count()).select_from(DeviceOverride)),
    )


async def test_a_level_is_proposed_with_its_checks_and_nothing_is_queued_before_the_user_confirms(client, db_session, publisher):
    headers, _ = await home(client, "lvl-propose@example.com")

    body = await propose(client, headers, "Set the water heater to 60 percent")

    assert body["status"] == "awaiting_confirmation" and body["command"] == "set_level" and body["level_percent"] == 60.0
    assert "60% of its rated power" in body["message"] and "Nothing is sent until you confirm" in body["message"]
    assert body["checks"]["level_bounds"] == "pass" and body["checks"]["kill_switch"] == "off"
    assert await counts(db_session) == (0, 0) and publisher.commands == []
    stored = await client.get(f"/assistant/actions/{body['proposal_id']}", headers=headers)
    assert stored.json()["level_percent"] == 60.0 and stored.json()["command"] == "set_level", "readable again from the stored proposal"
    waiting = (await client.get("/assistant/notifications", headers=headers)).json()
    assert any("60% of its rated power" in n["body"] for n in waiting if n["kind"] == "action_waiting_confirmation")


async def test_declining_or_rejecting_a_level_sends_nothing(client, db_session, publisher):
    headers, _ = await home(client, "lvl-decline@example.com")
    first = await propose(client, headers, "Set the water heater to 60 percent")
    second = await propose(client, headers, "Set the air conditioner to 50 percent")

    declined = await client.post(f"/assistant/actions/{first['proposal_id']}/confirm", json={"confirmed": False}, headers=headers)
    rejected = await client.post(f"/assistant/actions/{second['proposal_id']}/reject", headers=headers)

    assert declined.json()["status"] == "cancelled" and rejected.json()["status"] == "rejected"
    assert await counts(db_session) == (0, 0) and publisher.commands == []


async def test_a_confirmed_level_goes_through_the_outbox_to_the_worker_with_its_draw(client, db_session, publisher):
    headers, household_id = await home(client, "lvl-confirm@example.com")
    body = await propose(client, headers, "Set the water heater to 60 percent for 30 minutes")

    confirmed = await client.post(f"/assistant/actions/{body['proposal_id']}/confirm", json={"confirmed": True}, headers=headers)

    assert confirmed.status_code == 200 and confirmed.json()["status"] == "queued" and confirmed.json()["level_percent"] == 60.0
    assert publisher.commands == [], "accepted into the outbox, not yet on the wire"
    row = (await db_session.execute(select(DeviceCommandOutbox))).scalar_one()
    payload = json.loads(row.payload_json)
    assert (payload["command"], payload["level_percent"], payload["power_kw"], payload["duration_minutes"]) == ("set_level", 60.0, 1.2, 30)

    relay = OutboxRelay(publisher, settings)
    delivered = await relay.dispatch(db_session)
    assert delivered.sent == 1 and (publisher.commands[0].command, publisher.commands[0].level_percent, publisher.commands[0].power_kw) == ("set_level", 60.0, 1.2)

    result = await record_virtual_result(db_session, command_payload(publisher.commands[0]))
    assert result["applied"] is True and result["command"] == "set_level" and result["level_percent"] == 60.0
    override = (await db_session.execute(select(DeviceOverride))).scalar_one()
    assert (override.device, override.command, override.power_kw, override.duration_minutes, override.household_id) == ("water_heater", "set_level", 1.2, 30, household_id)
    final = (await client.get(f"/assistant/actions/{body['proposal_id']}", headers=headers)).json()
    assert final["status"] == "applied" and final["level_percent"] == 60.0
    events = [e["event"] for e in final["audit"]]
    assert events[:3] == ["proposed", "confirmed", "queued"] and events[-1] == "applied"
    assert "60%" in final["message"]


@pytest.mark.parametrize("text", [
    "Set the water heater to 5 percent",
    "Set the water heater to 150 percent",
    "Set the air conditioner to 0 percent",
    "Set the EV charger to 9 percent",
])
async def test_a_level_outside_the_bounds_is_refused_at_proposal_and_can_never_be_confirmed(client, db_session, publisher, text):
    headers, _ = await home(client, f"lvl-bounds-{abs(hash(text)) % 10**6}@example.com")

    body = await propose(client, headers, text)

    assert body["status"] == "rejected" and "level_out_of_range" in body["reasons"] and body["checks"]["level_bounds"] == "fail"
    assert "between 10% and 100%" in body["message"]
    again = await client.post(f"/assistant/actions/{body['proposal_id']}/confirm", json={"confirmed": True}, headers=headers)
    assert again.status_code == 409, "a refused proposal is not waiting for anything"
    assert await counts(db_session) == (0, 0) and publisher.commands == []


async def test_a_device_without_a_level_and_the_refrigerator_are_refused(client, db_session, publisher):
    headers, _ = await home(client, "lvl-unsupported@example.com")

    washer = await propose(client, headers, "Set the washing machine to 50 percent")
    fridge = await propose(client, headers, "Set the refrigerator to 50 percent")

    assert washer["status"] == "rejected" and "level_unsupported" in washer["reasons"]
    assert fridge["status"] == "rejected" and "critical_device" in fridge["reasons"]
    assert await counts(db_session) == (0, 0) and publisher.commands == []


async def test_the_kill_switch_stops_a_level_at_proposal_at_confirmation_and_at_delivery(client, db_session, publisher, monkeypatch):
    headers, _ = await home(client, "lvl-kill@example.com")
    waiting = await propose(client, headers, "Set the water heater to 60 percent")
    queued_later = await propose(client, headers, "Set the air conditioner to 50 percent")
    confirmed = await client.post(f"/assistant/actions/{queued_later['proposal_id']}/confirm", json={"confirmed": True}, headers=headers)
    assert confirmed.json()["status"] == "queued", "accepted while control was on"

    monkeypatch.setattr(settings, "DEVICE_KILL_SWITCH", True)

    # 1. a new request is refused outright
    assert "kill_switch" in (await propose(client, headers, "Set the water heater to 70 percent"))["reasons"]
    # 2. a proposal that was waiting cannot be confirmed into the queue
    late = await client.post(f"/assistant/actions/{waiting['proposal_id']}/confirm", json={"confirmed": True}, headers=headers)
    assert late.json()["status"] == "rejected" and "kill_switch" in late.json()["reasons"]
    # 3. a command already accepted is blocked at delivery and never reaches the broker
    delivered = await OutboxRelay(publisher, settings).dispatch(db_session)
    assert delivered.blocked == 1 and delivered.sent == 0 and publisher.commands == []
    assert (await client.get(f"/assistant/actions/{queued_later['proposal_id']}", headers=headers)).json()["status"] == "failed"
    assert (await db_session.execute(select(func.count()).select_from(DeviceCommandOutbox))).scalar_one() == 1


async def test_a_low_battery_refuses_a_level_like_it_refuses_starting_a_load(client, db_session, publisher):
    headers, _ = await home(client, "lvl-battery@example.com", soc=15.0)

    body = await propose(client, headers, "Set the water heater to 60 percent")

    assert body["status"] == "rejected" and "battery_below_reserve" in body["reasons"]
    assert await counts(db_session) == (0, 0)


async def test_changing_the_level_of_a_running_device_is_allowed_and_confirmed_on_its_own(client, db_session, publisher):
    headers, _ = await home(client, "lvl-change@example.com")
    first = await propose(client, headers, "Set the water heater to 60 percent")
    await client.post(f"/assistant/actions/{first['proposal_id']}/confirm", json={"confirmed": True}, headers=headers)
    await OutboxRelay(publisher, settings).dispatch(db_session)
    await record_virtual_result(db_session, command_payload(publisher.commands[0]))

    second = await propose(client, headers, "Set the water heater to 80 percent")

    assert second["status"] == "awaiting_confirmation" and second["level_percent"] == 80.0
    assert len(publisher.commands) == 1, "the first command only; the new level waits for its own confirmation"


# ------------------------------------------------------------------------------- the rule validator and the rule path


def codes(rule: dict) -> list[str]:
    try:
        validate_rule(rule, CTX)
    except RuleValidationError as error:
        return [p.code for p in error.problems]
    return []


def propose_action(action: str, device: str, **extra) -> dict:
    return {"kind": "propose_device_action", "action": action, "device": device, **extra}


@pytest.mark.parametrize("level", [1, 5, 9.5])
def test_a_rule_asking_for_a_level_below_the_minimum_is_refused_with_a_code(level):
    assert "level_out_of_bounds" in codes(raw(actions=[propose_action("set_level", "geyser", level_percent=level)]))


@pytest.mark.parametrize("level", [10, 50, 100])
def test_a_rule_asking_for_a_level_inside_the_bounds_is_accepted(level):
    assert codes(raw(actions=[propose_action("set_level", "geyser", level_percent=level)])) == []


def rule_with_level(rule_id="heater-level", level=60, action="set_level"):
    extra = {"level_percent": level} if action == "set_level" else {}
    return {
        "dsl_version": "1.0", "id": rule_id, "name": "Heater at a level on surplus", "timezone": "Asia/Kolkata",
        "trigger": {"kind": "all", "conditions": [
            {"kind": "compare", "metric": "solar.power_kw", "op": ">=", "value": 3.0},
            {"kind": "compare", "metric": "battery.soc_percent", "op": ">=", "value": 60.0},
        ]},
        "cooldown_seconds": 1800, "max_fires_per_day": 3,
        "actions": [{"kind": "propose_device_action", "action": action, "device": "dev_water_heater", **extra}],
    }


BASE = "/v2/assistant/automations"


async def active_rule(client, headers, rule) -> dict:
    created = await client.post(BASE, json={"rule": rule}, headers=headers)
    assert created.status_code == 201, created.text
    body = created.json()
    approved = await client.post(f"{BASE}/{body['id']}/approve", json={"fingerprint": body["fingerprint"]}, headers=headers)
    assert approved.status_code == 200, approved.text
    return body


async def test_a_rule_with_a_level_only_suggests_then_the_user_turns_the_suggestion_into_a_proposal_and_confirms(client, db_session, publisher):
    from app.modules.assistant.notifications.models import HomeNotification

    headers, household_id = await home(client, "lvl-rule@example.com")
    rule = await active_rule(client, headers, rule_with_level())

    # The rule fires: a suggestion, and nothing else. No proposal, no command, no outbox row.
    fired = await executor().process(db_session, household_id, make_reading(T0, solar_kw=3.5, soc_percent=70.0), T0)
    assert fired.fired == 1 and fired.suggested == 1
    suggestion = (await db_session.execute(select(HomeNotification).where(HomeNotification.kind == "automation_suggestion"))).scalar_one()
    assert "60%" in suggestion.body and suggestion.ref_id == rule["id"]
    assert await db_session.scalar(select(func.count()).select_from(ActionProposal)) == 0
    assert await counts(db_session) == (0, 0) and publisher.commands == []

    # The user acts on the suggestion: now there is a proposal, waiting. Still no command.
    proposed = await client.post(f"{BASE}/{suggestion.ref_id}/propose-action", headers=headers)
    assert proposed.status_code == 200, proposed.text
    body = proposed.json()
    assert body["status"] == "awaiting_confirmation" and body["command"] == "set_level" and body["level_percent"] == 60.0
    assert body["device"] == "water_heater"
    assert await counts(db_session) == (0, 0) and publisher.commands == [], "a proposal is not a command"

    # Only the user's confirmation queues it.
    confirmed = await client.post(f"/assistant/actions/{body['proposal_id']}/confirm", json={"confirmed": True}, headers=headers)
    assert confirmed.json()["status"] == "queued"
    row = (await db_session.execute(select(DeviceCommandOutbox))).scalar_one()
    assert json.loads(row.payload_json)["level_percent"] == 60.0


async def test_the_proposal_from_a_suggestion_runs_the_same_safety_checks_on_live_data_now(client, db_session, publisher, monkeypatch):
    headers, _ = await home(client, "lvl-rule-safety@example.com")
    rule = await active_rule(client, headers, rule_with_level())
    monkeypatch.setattr(settings, "DEVICE_KILL_SWITCH", True)

    body = (await client.post(f"{BASE}/{rule['id']}/propose-action", headers=headers)).json()

    assert body["status"] == "rejected" and "kill_switch" in body["reasons"]
    assert await counts(db_session) == (0, 0) and publisher.commands == []


async def test_a_turn_on_suggestion_becomes_a_proposal_the_same_way(client, db_session, publisher):
    headers, _ = await home(client, "lvl-rule-on@example.com")
    rule = await active_rule(client, headers, rule_with_level("heater-on", action="turn_on"))

    body = (await client.post(f"{BASE}/{rule['id']}/propose-action", headers=headers)).json()

    assert body["status"] == "awaiting_confirmation" and body["command"] == "on" and body["level_percent"] is None
    assert await counts(db_session) == (0, 0)


async def test_only_the_owner_of_an_active_untampered_rule_with_a_device_action_can_propose_from_it(client, db_session, publisher):
    headers, household_id = await home(client, "lvl-rule-owner@example.com")
    other_headers, _ = await home(client, "lvl-rule-stranger@example.com")
    pending = (await client.post(BASE, json={"rule": rule_with_level("pending-one")}, headers=headers)).json()
    notify_only = await active_rule(
        client, headers,
        {**rule_with_level("notify-one"), "actions": [{"kind": "notify", "channel": "app", "template": "battery_low", "params": {"threshold_percent": 20}}],
         "trigger": {"kind": "compare", "metric": "battery.soc_percent", "op": "<=", "value": 20}},
    )
    active = await active_rule(client, headers, rule_with_level("active-one"))

    assert (await client.post(f"{BASE}/{active['id']}/propose-action")).status_code == 401
    assert (await client.post(f"{BASE}/{active['id']}/propose-action", headers=other_headers)).status_code == 404, "another user's rule"
    assert (await client.post(f"{BASE}/{pending['id']}/propose-action", headers=headers)).status_code == 409, "not approved yet"
    assert (await client.post(f"{BASE}/{notify_only['id']}/propose-action", headers=headers)).status_code == 409, "it suggests no device action"
    assert (await client.post(f"{BASE}/{active['id']}/propose-action?index=3", headers=headers)).status_code == 409
    assert (await client.post(f"{BASE}/{active['id']}/propose-action?index=-1", headers=headers)).status_code == 400

    from app.agents_platform.automation.models import AutomationRuleDef

    row = (await db_session.execute(select(AutomationRuleDef).where(AutomationRuleDef.id == __import__("uuid").UUID(active["id"])))).scalar_one()
    row.rule_json = row.rule_json.replace('"level_percent":60.0', '"level_percent":90.0')
    await db_session.flush()
    tampered = await client.post(f"{BASE}/{active['id']}/propose-action", headers=headers)
    assert tampered.status_code == 409 and tampered.json()["error"]["code"] == "automation_fingerprint_mismatch"
    assert await db_session.scalar(select(func.count()).select_from(ActionProposal)) == 0
    assert await counts(db_session) == (0, 0)


async def test_a_suggestion_for_a_device_the_home_no_longer_has_cannot_become_a_proposal(client, db_session, publisher):
    headers, household_id = await home(client, "lvl-rule-gone@example.com")
    rule = await active_rule(client, headers, rule_with_level())
    # the user later removes the water heater from the home's appliances
    kept = [{"appliance_key": "fridge", "is_critical": True}, {"appliance_key": "wash", "is_critical": False}]
    removed = await client.put("/onboarding/appliances", json={"appliances": kept}, headers=headers)
    assert removed.status_code == 200, removed.text

    response = await client.post(f"{BASE}/{rule['id']}/propose-action", headers=headers)

    assert response.status_code == 409 and "no longer on this home" in response.json()["error"]["message"]
    assert await db_session.scalar(select(func.count()).select_from(ActionProposal)) == 0


def test_the_outbox_and_the_publisher_carry_the_level_and_old_rows_still_load():
    from app.agents_platform.agents.device_action.publisher import DeviceCommand

    old = DeviceCommand(**{"command_id": "c", "household_id": "h", "user_id": "u", "device": "water_heater", "command": "on", "duration_minutes": None, "power_kw": 2.0})
    assert old.level_percent is None, "a row written before this change has no level and loads as before"


# ------------------------------------------------------------------------ the broker message


class _FakeQueue:
    async def bind(self, exchange, routing_key):
        self.bound = (exchange, routing_key)


class _FakeExchange:
    def __init__(self) -> None:
        self.published: list[tuple[object, str]] = []

    async def publish(self, message, routing_key):
        self.published.append((message, routing_key))


class _FakeChannel:
    def __init__(self, exchange: _FakeExchange) -> None:
        self._exchange = exchange

    async def declare_exchange(self, *args, **kwargs):
        return self._exchange

    async def declare_queue(self, *args, **kwargs):
        return _FakeQueue()


class _FakeConnection:
    def __init__(self, exchange: _FakeExchange) -> None:
        self._exchange = exchange
        self.closed = False

    async def channel(self, **kwargs):
        return _FakeChannel(self._exchange)

    async def close(self):
        self.closed = True


async def test_the_message_on_the_wire_carries_the_level_and_the_draw(monkeypatch):
    """The simulator's consumer reads this JSON: a level that is dropped here would run the device at full power."""
    from app.agents_platform.agents.device_action import publisher as publisher_module
    from app.agents_platform.agents.device_action.publisher import DeviceCommand, RabbitDevicePublisher

    exchange = _FakeExchange()
    connection = _FakeConnection(exchange)

    async def connect(*args, **kwargs):
        return connection

    monkeypatch.setattr(publisher_module.aio_pika, "connect_robust", connect)
    command = DeviceCommand(
        command_id="cmd-1", household_id="home_x", user_id="u1", device="water_heater", command="set_level",
        duration_minutes=30, power_kw=1.2, level_percent=60.0,
    )

    assert await RabbitDevicePublisher("amqp://x", "telemetry", "q", "device.command").publish(command) == "cmd-1"

    (message, routing_key), = exchange.published
    body = json.loads(message.body)
    assert routing_key == "device.command" and connection.closed
    assert (body["command"], body["level_percent"], body["power_kw"], body["duration_minutes"]) == ("set_level", 60.0, 1.2, 30)
    assert body["applied"] is False and body["command_id"] == "cmd-1"
    assert handle_device_command(body)["applied"] is True, "what the publisher sends is what the worker accepts"
