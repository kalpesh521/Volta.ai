"""
The "How I worked this out" list: the input values an answer was built on, labelled for a homeowner.

Built by code from the same facts and analytics the answer model was shown, never by the model, so every value here is
real and the list cannot name an internal tool. Only values that exist are listed, in a fixed order of usefulness, and
the list is capped so the panel stays short. Pure, no I/O.
"""
from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

MAX_EVIDENCE = 8
_TINY_KW = 0.02  # below this an import or export is noise, not evidence


@dataclass(frozen=True)
class Evidence:
    label: str
    value: float | str
    unit: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {"label": self.label, "value": self.value, "unit": self.unit}


def _section(payload: Mapping[str, Any] | None, key: str) -> Mapping[str, Any]:
    value = (payload or {}).get(key)
    return value if isinstance(value, Mapping) else {}


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return round(float(value), 2)


class _Collector:
    def __init__(self) -> None:
        self.items: list[Evidence] = []
        self._labels: set[str] = set()

    def add(self, label: str, value: Any, unit: str | None, *, keep: Callable[[float], bool] = lambda _: True) -> None:
        number = _number(value)
        if number is None or not keep(number) or label in self._labels:
            return
        self._labels.add(label)
        self.items.append(Evidence(label, number, unit))

    def add_text(self, label: str, value: Any) -> None:
        if isinstance(value, str) and value.strip() and label not in self._labels:
            self._labels.add(label)
            self.items.append(Evidence(label, value.strip(), None))


def _appliance(out: _Collector, analytics: Mapping[str, Any]) -> None:
    advice = _section(analytics, "appliance")
    if not advice:
        return
    name = str(advice.get("device_name") or "Appliance")
    out.add(f"{name} draws", advice.get("rated_power_kw"), "kW")
    out.add("Expected grid import", advice.get("expected_grid_import_kw"), "kW")
    out.add("Grid cost per hour", advice.get("estimated_grid_cost_inr_per_hour"), "₹")


def _plan(out: _Collector, facts: Mapping[str, Any]) -> None:
    plan = _section(facts, "optimizer")
    if not plan:
        return
    for appliance in plan.get("appliances") or []:
        if isinstance(appliance, Mapping) and appliance.get("placed") and appliance.get("start"):
            when = f"{appliance['start']}-{appliance.get('end', '')}".rstrip("-")
            out.add(f"{str(appliance.get('name', 'appliance')).capitalize()} ({when})", appliance.get("rated_kw"), "kW")
    out.add("Plan saves", plan.get("savings_inr"), "₹", keep=lambda v: v > 0)
    out.add("Planned grid import", plan.get("grid_import_kwh"), "kWh")


def _forecast(out: _Collector, facts: Mapping[str, Any]) -> None:
    forecast = _section(facts, "forecast")
    if not forecast:
        return
    out.add("Expected solar, next 24 h", forecast.get("solar_kwh_next_24h"), "kWh")
    out.add("Expected peak solar", _section(forecast, "peak_solar").get("kw"), "kW")
    window = forecast.get("surplus_window")
    out.add_text("Spare solar window", window if isinstance(window, str) else None)


def _bill(out: _Collector, facts: Mapping[str, Any]) -> None:
    bill = _section(_section(facts, "bill_tariff"), "bill")
    out.add("Estimated bill", bill.get("total_inr"), "₹")
    out.add("Billed units", bill.get("billed_units_kwh"), "kWh")


def _live(out: _Collector, facts: Mapping[str, Any], analytics: Mapping[str, Any]) -> None:
    live, battery, grid = _section(facts, "live_energy"), _section(facts, "battery"), _section(facts, "grid")
    surplus = _section(analytics, "solar_surplus")
    out.add("Solar right now", live.get("solar_kw", surplus.get("solar_kw")), "kW")
    out.add("Home using", live.get("load_kw", surplus.get("load_kw")), "kW")
    if surplus.get("state") == "surplus":
        out.add("Spare solar", surplus.get("surplus_kw"), "kW")
    elif surplus.get("state") == "deficit":
        number = _number(surplus.get("surplus_kw"))
        out.add("Shortfall", abs(number) if number is not None else None, "kW")
    out.add("Battery charge", battery.get("soc_percent"), "%")
    out.add("Buying from grid", grid.get("import_kw"), "kW", keep=lambda v: v > _TINY_KW)
    out.add("Sending to grid", grid.get("export_kw"), "kW", keep=lambda v: v > _TINY_KW)


def _totals(out: _Collector, facts: Mapping[str, Any], analytics: Mapping[str, Any]) -> None:
    out.add("Battery backup at this load", _section(analytics, "backup").get("backup_hours"), "h")
    out.add("Saved today", _section(analytics, "savings").get("amount_inr"), "₹")
    daily = _section(facts, "today_summary")
    out.add("Solar today", daily.get("solar_generation_kwh"), "kWh")
    out.add("Bought from grid today", daily.get("grid_import_kwh"), "kWh")


def build_evidence(facts: Mapping[str, Any] | None, analytics: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    """The labelled input values behind an answer, most specific first. Empty when the answer used no data."""
    facts, analytics = facts or {}, analytics or {}
    out = _Collector()
    _appliance(out, analytics)
    _plan(out, facts)
    _forecast(out, facts)
    _bill(out, facts)
    _live(out, facts, analytics)
    _totals(out, facts, analytics)
    return [item.as_dict() for item in out.items[:MAX_EVIDENCE]]
