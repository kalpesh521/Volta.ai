"""
Reporter engine (pure: no database, no network, no model, no clock).

Input: the days of the period with data, the days of the previous period, the bill estimate. Output: a `ReportBody` with
totals, peak day, a comparison with the previous period, at most three insights, warnings, and a deterministic
narrative. Every number a reader or a polishing model may see is a field of the body, rounded once, here.

Honesty rules (each has a test):

* A day without readings is a gap, not a day of zero. Totals sum the days with data, and `coverage` says how many that is.
* The comparison uses per-day averages over days with data, so missing days do not make a period look quieter.
* A percentage of nothing is `None`, never 0 or infinity.
* The bill's `unverified` flag is carried to the body and to the narrative's wording.
* The bill is priced on the home's own tariff table by the shared engine (`reporter.bill`); a fallback table and every
  pricing assumption (ToD spread, gross metering) is stated in the warnings.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from app.agents_platform.ambient.history import DayTotals, Totals, sum_days
from app.agents_platform.ambient.reporter.models import (
    MAX_INSIGHTS,
    BillOut,
    Comparison,
    Coverage,
    DayMark,
    InsightOut,
    ReportBody,
    TotalsOut,
)
from app.agents_platform.ambient.reporter.periods import Period


@dataclass(frozen=True)
class ReportThresholds:
    self_consumption_points: float = 5.0
    import_change_percent: float = 10.0
    min_prev_avg_import_kwh: float = 0.5
    peak_day_ratio: float = 1.3
    peak_day_min_days: int = 3
    export_share_percent: float = 30.0


DEFAULT_THRESHOLDS = ReportThresholds()


def _r1(value: float) -> float:
    return round(value, 1)


def pct_change(new: float, old: float) -> float | None:
    """Change of `new` against `old` in percent, one decimal. None when `old` is zero."""
    if old <= 1e-9:
        return None
    return _r1((new - old) / old * 100.0)


def _avg(totals: Totals, attribute: str) -> float:
    return getattr(totals, attribute) / totals.days_with_data if totals.days_with_data else 0.0


def build_comparison(current: Totals, previous: Totals, previous_label: str) -> Comparison | None:
    if previous.days_with_data == 0 or current.days_with_data == 0:
        return None
    now_sc, then_sc = current.self_consumption_percent, previous.self_consumption_percent
    return Comparison(
        previous_label=previous_label,
        previous_days_with_data=previous.days_with_data,
        generation_change_percent=pct_change(_avg(current, "solar_kwh"), _avg(previous, "solar_kwh")),
        consumption_change_percent=pct_change(_avg(current, "consumption_kwh"), _avg(previous, "consumption_kwh")),
        import_change_percent=pct_change(_avg(current, "import_kwh"), _avg(previous, "import_kwh")),
        export_change_percent=pct_change(_avg(current, "export_kwh"), _avg(previous, "export_kwh")),
        self_consumption_change_points=None if now_sc is None or then_sc is None else _r1(now_sc - then_sc),
    )


def _mark(days: Sequence[DayTotals], key) -> DayMark | None:
    if not days:
        return None
    best = max(days, key=lambda d: (key(d), -d.day.toordinal()))  # the earliest day wins a tie
    return DayMark(date=best.day, kwh=_r1(key(best)))


def derive_insights(
    *,
    period: Period,
    current: Totals,
    previous: Totals,
    comparison: Comparison | None,
    days: Sequence[DayTotals],
    t: ReportThresholds = DEFAULT_THRESHOLDS,
) -> list[InsightOut]:
    """At most three, in a fixed priority order (so the same data always gives the same insights)."""
    found: list[InsightOut] = []
    unit = "week" if period.kind.value == "weekly" else "month"

    if comparison and comparison.self_consumption_change_points is not None:
        delta = comparison.self_consumption_change_points
        sc = current.self_consumption_percent
        if abs(delta) >= t.self_consumption_points and sc is not None:
            direction = "up" if delta > 0 else "down"
            found.append(
                InsightOut(
                    code="self_consumption_change",
                    text=f"You used {_r1(sc)}% of your own solar this {unit}, {direction} {_r1(abs(delta))} points from the {unit} before.",
                )
            )

    if comparison and comparison.import_change_percent is not None and _avg(previous, "import_kwh") >= t.min_prev_avg_import_kwh:
        change = comparison.import_change_percent
        if abs(change) >= t.import_change_percent:
            word = "more" if change > 0 else "less"
            found.append(
                InsightOut(
                    code="import_change",
                    text=(
                        f"You bought {_r1(_avg(current, 'import_kwh'))} kWh a day from the grid on average, "
                        f"{_r1(abs(change))}% {word} than the {unit} before."
                    ),
                )
            )

    if len(days) >= t.peak_day_min_days and current.consumption_kwh > 0:
        avg = _avg(current, "consumption_kwh")
        peak = max(days, key=lambda d: (d.consumption_kwh, -d.day.toordinal()))
        if avg > 0 and peak.consumption_kwh >= avg * t.peak_day_ratio:
            above = _r1((peak.consumption_kwh / avg - 1.0) * 100.0)
            found.append(
                InsightOut(
                    code="peak_day",
                    text=(
                        f"Your busiest day was {peak.day.day} {peak.day:%b} at {_r1(peak.consumption_kwh)} kWh, "
                        f"{above}% above your daily average of {_r1(avg)} kWh."
                    ),
                )
            )

    if current.solar_kwh > 0 and current.export_kwh > 0:
        share = current.export_kwh / current.solar_kwh * 100.0
        if share >= t.export_share_percent:
            found.append(
                InsightOut(
                    code="high_export",
                    text=(
                        f"You sent {_r1(share)}% of your solar ({_r1(current.export_kwh)} kWh) to the grid. "
                        "Using more of it during the day would cut what you buy later."
                    ),
                )
            )
    return found[:MAX_INSIGHTS]


def _narrative(
    kind: str, label: str, totals: TotalsOut, comparison: Comparison | None, bill: BillOut | None, coverage: Coverage
) -> str:
    parts = [
        f"Report for {label}. Your solar system generated {totals.generation_kwh} kWh and your home used "
        f"{totals.consumption_kwh} kWh. You bought {totals.import_kwh} kWh from the grid and sent {totals.export_kwh} kWh back"
        + (f", so {totals.self_consumption_percent}% of your solar stayed at home." if totals.self_consumption_percent is not None else ".")
    ]
    if coverage.days_with_data < coverage.days_expected:
        parts.append(f"Readings were available for {coverage.days_with_data} of {coverage.days_expected} days.")
    if comparison is not None:
        bits = []
        for name, change in (
            ("generation", comparison.generation_change_percent),
            ("home use", comparison.consumption_change_percent),
            ("grid import", comparison.import_change_percent),
        ):
            if change is not None:
                bits.append(f"{name} was {abs(change)}% {'higher' if change >= 0 else 'lower'}")
        if bits:
            parts.append(f"Per day with data, compared with {comparison.previous_label}: " + ", ".join(bits) + ".")
    if bill is not None:
        caveat = "" if bill.tariff_verified else " This is an estimate: the tariff used is not an official tariff order."
        what = "grid cost" if kind == "weekly" else "electricity bill"
        parts.append(f"Your estimated {what} for the days with readings is about {bill.total_inr:.0f} INR.{caveat}")
        if bill.export_payout_inr > 0:
            parts.append(f"The DISCOM pays about {bill.export_payout_inr:.0f} INR for exported solar, outside the bill.")
        if bill.banked_units_out_kwh > 0:
            parts.append(f"{bill.banked_units_out_kwh} banked units carry over to next month.")
    return " ".join(parts)


def build_report(
    *,
    period: Period,
    timezone: str,
    days: Sequence[DayTotals],
    previous_days: Sequence[DayTotals],
    previous_period: Period | None,
    bill: BillOut | None,
    thresholds: ReportThresholds = DEFAULT_THRESHOLDS,
) -> ReportBody:
    """Raises `ValueError` when the period has no day with data: there is nothing honest to report."""
    if not days:
        raise ValueError("a report needs at least one day with readings")
    current, previous = sum_days(days), sum_days(previous_days)
    coverage = Coverage(days_expected=period.length, days_with_data=current.days_with_data)
    sc = current.self_consumption_percent
    totals = TotalsOut(
        generation_kwh=_r1(current.solar_kwh),
        consumption_kwh=_r1(current.consumption_kwh),
        import_kwh=_r1(current.import_kwh),
        export_kwh=_r1(current.export_kwh),
        self_consumption_percent=None if sc is None else _r1(sc),
    )
    comparison = build_comparison(current, previous, previous_period.label if previous_period else "the period before")
    insights = derive_insights(period=period, current=current, previous=previous, comparison=comparison, days=days, t=thresholds)

    warnings: list[str] = []
    if coverage.days_with_data < coverage.days_expected:
        warnings.append(
            f"Only {coverage.days_with_data} of {coverage.days_expected} days had readings, so totals cover those days only."
        )
    if comparison is not None and previous_period is not None and previous.days_with_data < previous_period.length:
        warnings.append(
            f"The comparison period had readings for {previous.days_with_data} of {previous_period.length} days; "
            "the comparison uses averages per day with data."
        )
    unverified = bill is not None and not bill.tariff_verified
    if unverified:
        warnings.append("The rupee figure is an estimate on an illustrative tariff, not an official tariff order.")
    if bill is not None and bill.tariff_is_fallback:
        warnings.append(
            "Your own tariff settings were not available, so the bill uses a fallback tariff and may differ from the Bills page."
        )
    if bill is not None:
        warnings.extend(n for n in bill.notes if n not in warnings)

    return ReportBody(
        kind=period.kind.value,
        period_key=period.key,
        label=period.label,
        start=period.start,
        end=period.end,
        timezone=timezone,
        coverage=coverage,
        totals=totals,
        peak_day=_mark(days, lambda d: d.consumption_kwh),
        best_solar_day=_mark(days, lambda d: d.solar_kwh),
        comparison=comparison,
        bill=bill,
        unverified=unverified,
        insights=insights,
        narrative=_narrative(period.kind.value, period.label, totals, comparison, bill, coverage),
        narration="deterministic",
        warnings=warnings,
    )
