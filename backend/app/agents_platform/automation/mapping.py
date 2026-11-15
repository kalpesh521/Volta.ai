"""
Bridges from the DSL to the rest of the platform, without importing its DB models.

- `proposed_command` turns a `propose_device_action` into the (device, command, duration, level) the confirm-before-act
  workflow in `agents/device_action` understands. `turn_on`/`turn_off` map to its "on"/"off"; `set_level` is its
  `set_level` command with a `level_percent` (bounded by `safety.py`, re-checked by the device worker).
- `proposal_question` renders that command as the plain sentence the workflow's own parser reads back to the same device,
  command, duration and level (a test proves the round trip). A rule never creates a command: when it fires it only notifies
  or suggests, and the user turns a suggestion into a *proposal* with `POST /v2/assistant/automations/{id}/propose-action`,
  which calls the same `ActionService.propose` as typing the sentence in the chat. The user still confirms it.
- `notification_for` renders a `notify` action into the fields of `HomeNotification`.
- `legacy_automation_fields` projects a rule onto the old `AutomationRule` columns (name, device, command, mode, enabled).
  That table cannot hold conditions, schedules or notify-only rules, so this returns None for those: the lead should
  store the full DSL JSON + fingerprint + state alongside (see the report), and use this only for the legacy row.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.agents_platform.automation.dsl import NotifyAction, ProposeDeviceAction, Rule
from app.agents_platform.automation.templates import RenderedNotification, render_notification

_COMMANDS = {"turn_on": "on", "turn_off": "off", "set_level": "set_level"}
LEGACY_MODE = "dsl_v1"


@dataclass(frozen=True)
class ProposedCommand:
    device: str
    command: str  # "on" | "off" | "set_level"
    duration_minutes: int | None = None
    level_percent: float | None = None


def proposed_command(action: ProposeDeviceAction) -> ProposedCommand:
    return ProposedCommand(action.device, _COMMANDS[action.action], action.duration_minutes, action.level_percent)


def proposal_question(command: ProposedCommand, device_type: str) -> str:
    """
    The request, in words, for `device_type` (for example `water_heater`): "turn on the water heater for 30 minutes",
    "set the water heater to 60 percent". The workflow's parser reads it back to the same fields.
    """
    name = device_type.replace("_", " ")
    if command.command == "set_level":
        text = f"set the {name} to {command.level_percent:g} percent"
    else:
        text = f"turn {command.command} the {name}"
    if command.duration_minutes:
        text += f" for {command.duration_minutes} minutes"
    return text


def notification_for(action: NotifyAction, rule: Rule) -> RenderedNotification:
    return render_notification(action.template, action.params, rule.name, action.channel)


def legacy_automation_fields(rule: Rule) -> dict[str, Any] | None:
    for action in rule.actions:
        if isinstance(action, ProposeDeviceAction) and action.action in {"turn_on", "turn_off"}:
            return {
                "name": rule.name[:80],
                "device": action.device,
                "command": _COMMANDS[action.action],
                "surplus_kw_min": None,
                "soc_percent_min": None,
                "mode": LEGACY_MODE,
                "enabled": rule.enabled,
            }
    return None
