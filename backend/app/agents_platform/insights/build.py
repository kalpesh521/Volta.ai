"""
Pure mapping from what the Forecast and Optimizer agents computed to the Insights API shapes. No I/O, no clock.

Nothing here computes energy or money: points come from the forecast facts, the battery curve and the appliance windows
from the solved plan. The only arithmetic is the day total, which is the sum of the very points returned, so the tile
and the curve can never disagree.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta
from typing import Any

from app.agents_platform.agents.optimizer.models import ApplianceSchedule, BatterySpec, OptimizationResult
from app.agents_platform.insights.schemas import BatteryPlanOut, BatteryPointOut, BestTimeOut, ForecastPointOut

MAX_BEST_TIMES = 3


def forecast_points(facts: Mapping[str, Any], hours: int) -> list[ForecastPointOut]:
    """The first `hours` hourly rows of the forecast facts (`hourly`: t, solar_kw, solar_kw_p10, solar_kw_p90)."""
    points: list[ForecastPointOut] = []
    for row in list(facts.get("hourly") or [])[:hours]:
        start = datetime.fromisoformat(str(row["t"]))
        likely = float(row["solar_kw"])
        points.append(
            ForecastPointOut(
                hour=start.strftime("%H:%M"),
                start=start,
                low=float(row.get("solar_kw_p10", likely)),
                likely=likely,
                high=float(row.get("solar_kw_p90", likely)),
            )
        )
    return points


def day_total(points: Sequence[ForecastPointOut], attribute: str) -> float | None:
    """kWh over the points (each is the mean kW of one hour), rounded to 0.1. None for no points."""
    if not points:
        return None
    return round(sum(getattr(p, attribute) for p in points), 1)


def battery_plan(result: OptimizationResult, battery: BatterySpec) -> BatteryPlanOut | None:
    """State of charge now and at the end of every planned hour. None when the plan has no battery or no hours."""
    if not result.slots or result.totals is None or result.totals.final_soc_percent is None:
        return None
    step = timedelta(minutes=result.slot_minutes)
    first = result.slots[0].start
    points = [BatteryPointOut(hour=first.strftime("%H:%M"), at=first, soc=round(battery.current_soc_percent, 1))]
    for slot in result.slots:
        end = slot.start + step
        points.append(BatteryPointOut(hour=end.strftime("%H:%M"), at=end, soc=round(slot.soc_percent, 1)))
    return BatteryPlanOut(
        reserve_percent=round(battery.min_soc_percent, 1),
        capacity_kwh=round(battery.usable_capacity_kwh, 1),
        points=points,
    )


def _label(moment: datetime, today) -> str:
    text = moment.strftime("%H:%M")
    return text if moment.date() == today else f"{text} tomorrow"


def _best_time(a: ApplianceSchedule, *, today, unverified: bool) -> BestTimeOut | None:
    if a.critical or not a.placed or a.start is None or a.end is None:
        return None
    usual = a.preferred_start.strftime("%H:%M")
    saving: float | None
    if a.saves_inr is None:
        saving = None
    elif a.shifted:
        saving = round(max(0.0, a.saves_inr), 2)
    else:
        saving = 0.0
    if saving is None:
        basis = f"Your usual time ({usual}) would go over your sanctioned load, so this is the nearest time that fits."
    elif saving > 0:
        basis = f"One run at this time instead of {usual}, priced on your tariff and tomorrow's solar forecast."
    else:
        basis = f"{usual} is already the cheapest time for one run."
    if unverified and saving:
        basis += " Estimate: the tariff used is illustrative, not an official tariff order."
    return BestTimeOut(
        appliance=a.name.capitalize(),
        window=f"{_label(a.start, today)}-{a.end.strftime('%H:%M')}",
        usual_start=usual,
        saving_inr=saving,
        unverified=unverified,
        basis=basis,
    )


def best_times(result: OptimizationResult, *, unverified: bool) -> list[BestTimeOut]:
    """Shiftable appliances the plan placed, biggest saving per run first (ties by name), at most three."""
    if not result.slots:
        return []
    today = result.slots[0].start.date()
    found = [b for a in result.appliances if (b := _best_time(a, today=today, unverified=unverified)) is not None]
    found.sort(key=lambda b: (-(b.saving_inr or 0.0), b.appliance))
    return found[:MAX_BEST_TIMES]
