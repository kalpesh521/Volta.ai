"""
Virtual-device command result: a static rule, used only with DEVICE_COMMAND_RESULT_MODE=virtual (no device to answer).

In the normal `device` mode the simulator acknowledges each command with what it really did and `results.py` records
that instead; nothing here is consulted.
"""
from __future__ import annotations

from typing import Any

from app.agents_platform.agents.device_action.safety import LEVEL_COMMAND, LEVEL_DEVICES, level_in_bounds

VIRTUAL_DEVICES = frozenset(
    {
        "water_heater",
        "washing_machine",
        "air_conditioner",
        "water_pump",
        "ev_charger",
    }
)


def handle_device_command(payload: dict[str, Any]) -> dict[str, Any]:
    required = ("command_id", "household_id", "device", "command")
    missing = [key for key in required if not payload.get(key)]
    if missing:
        return {"applied": False, "status": "invalid", "missing": missing}
    command = payload.get("command")
    if command not in {"on", "off", "schedule", LEVEL_COMMAND}:
        return {"applied": False, "status": "invalid", "command_id": payload.get("command_id")}
    if command == LEVEL_COMMAND and not _valid_level(payload):
        # Defence in depth: the proposal already refused these, but a command that skipped it (a bug, a hand-made message)
        # must still not move a device outside the bounds.
        return {"applied": False, "status": "invalid", "reason": "level", "command_id": payload.get("command_id")}
    if command == "schedule" and not payload.get("duration_minutes"):
        return {"applied": False, "status": "invalid", "command_id": payload.get("command_id")}
    if payload["device"] not in VIRTUAL_DEVICES:
        return {
            "applied": False,
            "status": "no_device_adapter",
            "command_id": payload["command_id"],
            "household_id": payload["household_id"],
            "device": payload["device"],
            "command": command,
        }
    if command == LEVEL_COMMAND:
        return {
            "applied": True,
            "status": "virtual_applied",
            "command_id": payload["command_id"],
            "household_id": payload["household_id"],
            "device": payload["device"],
            "command": LEVEL_COMMAND,
            "level_percent": float(payload["level_percent"]),
            "duration_minutes": payload.get("duration_minutes"),
            "power_kw": payload.get("power_kw"),
        }
    return {
        "applied": True,
        "status": "virtual_applied",
        "command_id": payload["command_id"],
        "household_id": payload["household_id"],
        "device": payload["device"],
        "command": "on" if command == "schedule" else command,
        "duration_minutes": payload.get("duration_minutes"),
        "power_kw": payload.get("power_kw"),
    }


def _valid_level(payload: dict[str, Any]) -> bool:
    level = payload.get("level_percent")
    return (
        payload.get("device") in LEVEL_DEVICES
        and isinstance(level, (int, float))
        and not isinstance(level, bool)
        and level_in_bounds(float(level))
        and payload.get("power_kw") is not None  # the simulator needs the draw, not just the share
    )
