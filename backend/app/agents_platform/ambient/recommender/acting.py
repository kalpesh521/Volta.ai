"""
When does a recommendation count as `acted`? (pure: no database, no clock, no model)

A recommendation is acted on when the **user** does the thing it advised, and the platform recorded it. Two events count:
the user confirms a device action (it was queued), or the user approves an automation rule that proposes one. Both are
turned into an `ActedSignal` (see `ambient/acted.py`); `matches` decides, per recommendation kind, whether a signal
fulfils it. The rules are deliberately narrow and written down here, so "acted" never means "something vaguely related
happened":

| Kind                    | Counts as acted                                                                     |
|-------------------------|-------------------------------------------------------------------------------------|
| `shift_appliance`       | starting (`on`, `schedule`, `set_level`) the very appliance the advice names        |
| `use_surplus`           | starting any heavy, deferrable load (`HEAVY_LOADS`): the advice says "run heavy appliances" |
| the other four kinds    | never automatically: they name no device. The user can say so with `POST .../acted` |

On top of the kind match, the service requires the same user, the same home, a status of `new` or `seen`, and the signal's
time inside the advice's validity window. A model never sets the status.
"""
from __future__ import annotations

import json
import re
from collections.abc import Mapping
from typing import Any

from app.agents_platform.ambient.acted import ActedSignal
from app.agents_platform.ambient.recommender.models import Kind

# Commands that start or change a load. `off` and the legacy rule words are normalised by `_command`.
STARTING_COMMANDS = frozenset({"on", "schedule", "set_level"})
# Loads that can be moved to a sunny hour. The air conditioner and the refrigerator are not deferrable.
HEAVY_LOADS = frozenset({"washing_machine", "water_heater", "ev_charger", "water_pump"})
_COMMAND_WORDS = {"turn_on": "on"}  # the DSL's word for "on"; `turn_off` and anything else never starts a load


def device_slug(name: object) -> str:
    """'Washing machine' -> 'washing_machine' (the device keys used everywhere else)."""
    return re.sub(r"[^a-z0-9]+", "_", str(name).strip().lower()).strip("_")


def _command(value: str) -> str:
    return _COMMAND_WORDS.get(value, value)


def matches(kind: str, facts: Mapping[str, Any], signal: ActedSignal) -> bool:
    """True if `signal` fulfils a recommendation of this kind with these facts. Says nothing about scope or time."""
    if _command(signal.command) not in STARTING_COMMANDS:
        return False
    if kind == Kind.SHIFT_APPLIANCE.value:
        appliance = facts.get("appliance")
        name = appliance.get("name") if isinstance(appliance, Mapping) else None
        return name is not None and device_slug(name) == signal.device
    if kind == Kind.USE_SURPLUS.value:
        return signal.device in HEAVY_LOADS
    return False


def facts_of(facts_json: str | None) -> Mapping[str, Any]:
    """The stored facts, or an empty mapping if the column is unreadable (a corrupt row matches nothing)."""
    try:
        value = json.loads(facts_json or "{}")
    except ValueError:
        return {}
    return value if isinstance(value, Mapping) else {}
