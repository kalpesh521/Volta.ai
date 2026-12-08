"""
The DSL view of the built-in alerts in `domain/alerts.py`: the subset the rule engine can express, for previews, dry runs
and the rule builder's "what would fire" explanations.

These rules are NOT what raises the home's alerts. The alert worker (`app/workers/alerts.py`) runs
`domain/alerts.evaluate_home`, which also covers what the DSL cannot say (sun position, actual vs expected solar, data
freshness, the day's integral). The thresholds here are read from that module's constants, never copied, and a parity
test replays both on the same readings.

Expressible here: low battery during a power cut (grid down AND SoC within the margin of the reserve), the outage itself,
and sustained import close to the sanctioned load (only when the home's sanctioned load is known).
"""
from __future__ import annotations

from app.agents_platform.automation.dsl import Rule
from app.modules.assistant.domain.alerts import (
    HIGH_IMPORT_CLEAR_FRACTION,
    HIGH_IMPORT_COOLDOWN_SECONDS,
    HIGH_IMPORT_FRACTION,
    HIGH_IMPORT_SUSTAIN_SECONDS,
    LOW_BATTERY_COOLDOWN_SECONDS,
    LOW_BATTERY_REARM_PERCENT,
    low_battery_trigger,
)

BUILTIN_PREFIX = "builtin."
_MAX_HYSTERESIS = 0.5


def _relative(margin: float, threshold: float) -> float:
    """The DSL's hysteresis is relative to the threshold; express an absolute margin in those terms."""
    if threshold <= 0:
        return 0.0
    return round(min(_MAX_HYSTERESIS, margin / threshold), 4)


def builtin_alert_rules(
    *,
    reserve_percent: float = 20.0,
    sanctioned_load_kw: float | None = None,
    sustained_import_seconds: int = HIGH_IMPORT_SUSTAIN_SECONDS,
) -> list[Rule]:
    low_at = low_battery_trigger(reserve_percent)
    rules = [
        Rule.model_validate({
            "id": f"{BUILTIN_PREFIX}low_battery",
            "name": "Low battery in a power cut",
            "trigger": {"kind": "all", "conditions": [
                {"kind": "compare", "metric": "grid.available", "op": "==", "value": 0},
                {"kind": "compare", "metric": "battery.soc_percent", "op": "<=", "value": low_at},
            ]},
            "cooldown_seconds": LOW_BATTERY_COOLDOWN_SECONDS,
            "hysteresis": _relative(LOW_BATTERY_REARM_PERCENT, low_at),
            "actions": [{"kind": "notify", "channel": "push", "template": "battery_low",
                         "params": {"threshold_percent": low_at}}],
        }),
        Rule.model_validate({
            "id": f"{BUILTIN_PREFIX}grid_outage",
            "name": "Grid outage",
            "trigger": {"kind": "compare", "metric": "grid.available", "op": "==", "value": 0},
            "cooldown_seconds": 900,
            "actions": [{"kind": "notify", "channel": "push", "template": "grid_outage"}],
        }),
    ]
    if sanctioned_load_kw and sanctioned_load_kw > 0:
        limit = round(HIGH_IMPORT_FRACTION * sanctioned_load_kw, 3)
        rules.append(Rule.model_validate({
            "id": f"{BUILTIN_PREFIX}high_grid_import",
            "name": "Import close to sanctioned load",
            "trigger": {"kind": "compare", "metric": "grid.import_kw", "op": ">", "value": limit},
            "for_seconds": sustained_import_seconds,
            "cooldown_seconds": HIGH_IMPORT_COOLDOWN_SECONDS,
            "hysteresis": _relative((HIGH_IMPORT_FRACTION - HIGH_IMPORT_CLEAR_FRACTION) * sanctioned_load_kw, limit),
            "actions": [{"kind": "notify", "channel": "app", "template": "high_grid_import",
                         "params": {"threshold_kw": limit}}],
        }))
    return rules
