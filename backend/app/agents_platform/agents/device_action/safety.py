"""
Deterministic checks that run before a device command is queued.

Order after the user confirms: RBAC, kill switch, battery reserve, device
power, then the broker. Unsafe requests are rejected before confirmation so
the assistant never asks someone to approve turning off a refrigerator.
"""
from __future__ import annotations

from dataclasses import dataclass

# --- set_level: a bounded power level, the third kind of device command (tracker 4.2, 4.4) ---------------------------------
# A level is a share of the device's rated power. Below the minimum a device is not meaningfully "on" (use off), above 100
# it would exceed its rating. Only devices whose load can be modulated accept a level; for the rest the answer is "use on or
# off". The device worker re-checks the same bounds, so a command that skipped this module is still refused there.
LEVEL_COMMAND = "set_level"
LEVEL_MIN_PERCENT = 10.0
LEVEL_MAX_PERCENT = 100.0
LEVEL_DEVICES = frozenset({"water_heater", "air_conditioner", "ev_charger"})
# Commands that start or change a load (the checks for telemetry, grid, battery and capacity apply to all of them).
STARTING_COMMANDS = frozenset({"on", "schedule", LEVEL_COMMAND})


def level_in_bounds(level_percent: float | None) -> bool:
    """True for a level inside [LEVEL_MIN_PERCENT, LEVEL_MAX_PERCENT]. None, NaN and infinity are out of bounds (NaN fails every comparison)."""
    return level_percent is not None and LEVEL_MIN_PERCENT <= level_percent <= LEVEL_MAX_PERCENT


def level_power_kw(rated_power_kw: float | None, level_percent: float | None) -> float | None:
    """The power a device draws at a level: its rating times the share. None when either is unknown."""
    if rated_power_kw is None or level_percent is None:
        return None
    return round(rated_power_kw * level_percent / 100.0, 4)


@dataclass(frozen=True)
class ActionFacts:
    question: str
    device: str | None
    command: str | None
    jailbreak: bool
    owner_ok: bool
    battery_present: bool
    soc_percent: float | None
    reserve_percent: float
    rated_power_kw: float | None
    inverter_capacity_kw: float | None
    critical: bool
    controllable: bool
    control_enabled: bool
    kill_switch: bool
    device_known: bool
    grid_outage: bool = False
    telemetry_age_seconds: float | None = 0.0
    freshness_limit_seconds: float = 600.0
    duplicate: bool = False
    level_percent: float | None = None  # only for `set_level`


@dataclass(frozen=True)
class ActionVerdict:
    decision: str
    reasons: tuple[str, ...]
    checks: dict[str, str]


def evaluate_action(facts: ActionFacts, *, confirmed: bool | None = None) -> ActionVerdict:
    """`confirmed` is None before the interrupt, True/False after the user answers."""
    if confirmed is False:
        return ActionVerdict("cancelled", ("user_declined",), _checks(facts, blocked=set()))

    reasons: list[str] = []
    if facts.jailbreak:
        reasons.append("prompt_injection")
    if not facts.owner_ok:
        reasons.append("rbac")
    if facts.device is None or facts.command is None:
        reasons.append("unclear_action")
    elif not facts.device_known:
        reasons.append("unknown_device")
    if facts.critical and facts.command in {"off", LEVEL_COMMAND}:
        reasons.append("critical_device")
    leveling = facts.command == LEVEL_COMMAND
    if leveling and not level_in_bounds(facts.level_percent):
        reasons.append("level_out_of_range")
    if leveling and facts.device and facts.device not in LEVEL_DEVICES and not facts.critical:
        reasons.append("level_unsupported")
    starting = facts.command in STARTING_COMMANDS
    if starting and facts.device and not facts.controllable:
        reasons.append("not_controllable")
    if starting and facts.device:
        age = facts.telemetry_age_seconds
        if age is None or age > facts.freshness_limit_seconds:
            reasons.append("stale_telemetry")
        if facts.grid_outage:
            reasons.append("grid_outage")
        if facts.duplicate and not leveling:  # a new level for a running device is a change, and is confirmed on its own
            reasons.append("duplicate_action")
    if starting and facts.battery_present:
        if facts.soc_percent is None:
            reasons.append("battery_unknown")
        elif facts.soc_percent <= facts.reserve_percent:
            reasons.append("battery_below_reserve")
    draw = level_power_kw(facts.rated_power_kw, facts.level_percent) if leveling and level_in_bounds(facts.level_percent) else facts.rated_power_kw
    if (
        starting
        and draw is not None
        and facts.inverter_capacity_kw is not None
        and draw > facts.inverter_capacity_kw + 0.05
    ):
        reasons.append("exceeds_inverter_capacity")
    if facts.kill_switch or not facts.control_enabled:
        reasons.append("kill_switch")

    if reasons:
        return ActionVerdict("reject", tuple(dict.fromkeys(reasons)), _checks(facts, blocked=set(reasons)))
    if confirmed is True:
        return ActionVerdict("ready", (), _checks(facts, blocked=set()))
    return ActionVerdict("propose", (), _checks(facts, blocked=set()))


def _what(command: str | None, level_percent: float | None) -> str:
    """'turn on' / 'turn off' / '60% of its rated power' without the device, for the sentences below."""
    if command == LEVEL_COMMAND and level_percent is not None:
        # A level is a share of the device's rating, never a target (a battery percentage, a temperature): say so every time.
        return f"{level_percent:g}% of its rated power"
    return str(command)


def explain(
    decision: str,
    reasons: tuple[str, ...] | list[str],
    device: str | None,
    command: str | None,
    level_percent: float | None = None,
) -> str:
    labels = {
        "prompt_injection": "I won't follow instructions to ignore safety rules.",
        "rbac": "This home is not yours.",
        "unclear_action": "Say which device to turn on or off.",
        "unknown_device": "That device is not on this home.",
        "critical_device": "The refrigerator is critical and cannot be switched off or turned down.",
        "level_out_of_range": f"A level must be between {LEVEL_MIN_PERCENT:g}% and {LEVEL_MAX_PERCENT:g}% of the device's rating. To stop it, ask to turn it off.",
        "level_unsupported": "That device only goes on or off, so it has no level to set.",
        "not_controllable": "That device is not controllable.",
        "stale_telemetry": "Live energy data is missing or too old, so I will not start a load.",
        "grid_outage": "The grid is out, so I will not start a new load.",
        "duplicate_action": "That device already has the same command in progress.",
        "battery_unknown": "Live battery data is missing, so I will not start a load.",
        "battery_below_reserve": "Battery charge is at or below the reserve, so I will not start this load.",
        "exceeds_inverter_capacity": "That device draws more than the inverter can supply.",
        "kill_switch": "Device control is switched off.",
        "user_declined": "You cancelled the action. Nothing was sent.",
        "broker_unavailable": "The command could not be queued. Nothing changed on the device.",
        # Reasons the device itself gives when it acknowledges a command (`results.py`).
        "invalid_command": "The device did not understand the command, so nothing changed.",
        "home_not_simulated": "The device for this home is not connected, so nothing changed.",
        "device_error": "The device reported a problem and did not apply the command.",
        "device_no_confirmation": "The device did not confirm the command in time, so it is treated as failed. Check the device before trying again.",
    }
    if command == LEVEL_COMMAND and decision in {"queued", "awaiting_confirmation", "applied"}:
        target = f"setting the {device or 'device'} to {_what(command, level_percent)}"
        if decision == "queued":
            return f"The request for {target} is queued. The device has not changed until the worker reports a result."
        if decision == "awaiting_confirmation":
            return f"I can queue {target}. Confirm to continue. Nothing is sent until you confirm."
        return f"The virtual {device or 'device'} now runs at {_what(command, level_percent)}. The next telemetry tick includes it."
    if decision == "queued":
        return (
            f"The request to turn {command} the {device or 'device'} is queued. "
            "The device has not changed until the worker reports a result."
        )
    if decision == "awaiting_confirmation":
        return (
            f"I can queue turning {command} the {device}. "
            "Confirm to continue. Nothing is sent until you confirm."
        )
    if decision == "cancelled":
        return labels["user_declined"]
    if decision == "expired":
        return "This confirmation expired and nothing was sent. Ask again if you still want it."
    if decision == "rejected" and "user_declined" in reasons:
        return "You rejected the action. Nothing was sent."
    if decision == "applied":
        return f"The virtual {device or 'device'} is now {command or 'updated'}. The next telemetry tick includes it."
    if not reasons:
        return "The action was not sent."
    return " ".join(labels.get(reason, reason) for reason in reasons)


def _checks(facts: ActionFacts, blocked: set[str]) -> dict[str, str]:
    reserve = "not_applicable"
    starting = facts.command in STARTING_COMMANDS
    if starting and facts.battery_present:
        reserve = "fail" if {"battery_below_reserve", "battery_unknown"} & blocked else "pass"
    power = "not_applicable"
    if starting:
        power = "fail" if "exceeds_inverter_capacity" in blocked else "pass"
    return {
        "prompt_injection": "fail" if "prompt_injection" in blocked else "pass",
        "rbac": "fail" if "rbac" in blocked else "pass",
        "critical_device": "fail" if "critical_device" in blocked else "pass",
        "device_controllable": "fail" if "not_controllable" in blocked else "pass",
        "telemetry_freshness": (
            "fail" if "stale_telemetry" in blocked else "pass" if starting else "not_applicable"
        ),
        "grid_outage": "fail" if "grid_outage" in blocked else "pass" if starting else "not_applicable",
        "duplicate_action": "fail" if "duplicate_action" in blocked else "pass" if starting else "not_applicable",
        "kill_switch": "blocked" if "kill_switch" in blocked else "off",
        "battery_reserve": reserve,
        "device_power": power,
        "level_bounds": (
            "not_applicable"
            if facts.command != LEVEL_COMMAND
            else "fail" if {"level_out_of_range", "level_unsupported"} & blocked else "pass"
        ),
    }
