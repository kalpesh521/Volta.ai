"""
Net-metering unit bank: the units a home has exported beyond what it imported, carried forward bill to bill.

The rule (what an Indian DISCOM net-metering bill does; the arithmetic is the calculator's own `_net_units`, so the
bank here always agrees with a priced bill):

* Each billing cycle, export and the units brought forward offset import 1:1. Units still left over are BANKED
  and carried into the next cycle. A cycle that imports more than it exports draws the bank down.
* At the end of the settlement year (the cycle ending in `ExportRules.settlement_month`, March by default for
  the April-March financial year) units still banked are paid at `surplus_settlement_per_kwh` (about the APPC)
  and the bank starts again at zero.
* Net billing, gross metering and no-export tariffs do not bank units: `banking_unavailable_reason` says why.

Billing cycles: monthly cycles are calendar months. Bimonthly cycles are pairs of months counted from the start
of the settlement year (April-May, June-July, ... February-March for a March settlement), so the settlement
always falls on a cycle end.

History is limited (TimescaleDB keeps `retention` days), so `net_metering_position` counts the bank only from
the later of the settlement-year start and the oldest day history can hold. When that is after the year start,
units banked earlier are NOT known and the result says so (`opening_known=False`). Days without meter data
count as zero (never scaled up) and are reported as coverage.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from app.agents_platform.agents.bill_tariff.calculator import ZERO, calculate_bill
from app.agents_platform.agents.bill_tariff.models import MonthlyUsage, TariffTable, round_money

MONTH_NAMES = ("", "January", "February", "March", "April", "May", "June", "July", "August", "September",
               "October", "November", "December")


# --------------------------------------------------------------------------- calendar


def _add_months(day: date, months: int) -> date:
    """First of the month `months` after `day`'s month."""
    index = day.year * 12 + (day.month - 1) + months
    return date(index // 12, index % 12 + 1, 1)


def settlement_year(day: date, settlement_month: int = 3) -> tuple[date, date]:
    """(first day, last day) of the settlement year containing `day`. March -> 1 April to 31 March."""
    start_month = settlement_month % 12 + 1
    year = day.year if day.month >= start_month else day.year - 1
    start = date(year, start_month, 1)
    return start, _add_months(start, 12) - timedelta(days=1)


def billing_cycle(day: date, cycle: str = "monthly", settlement_month: int = 3) -> tuple[date, date]:
    """(first day, last day) of the billing cycle containing `day`."""
    months = 2 if cycle == "bimonthly" else 1
    year_start, _ = settlement_year(day, settlement_month)
    offset = (day.year - year_start.year) * 12 + day.month - year_start.month
    start = _add_months(year_start, offset - offset % months)
    return start, _add_months(start, months) - timedelta(days=1)


def cycles_between(start: date, end: date, cycle: str = "monthly", settlement_month: int = 3) -> list[tuple[date, date]]:
    """Every billing cycle that overlaps [start, end], oldest first (unclipped)."""
    out: list[tuple[date, date]] = []
    cursor = start
    while cursor <= end:
        bounds = billing_cycle(cursor, cycle, settlement_month)
        out.append(bounds)
        cursor = bounds[1] + timedelta(days=1)
    return out


# --------------------------------------------------------------------------- the bank


@dataclass(frozen=True)
class CycleUsage:
    """Metered kWh for one billing cycle (or the part of it Volta has data for)."""

    start: date
    end: date
    import_kwh: Decimal
    export_kwh: Decimal
    days: int
    days_with_data: int
    # Last cycle of the settlement year, already closed: units still banked after it are paid out.
    settles: bool = False


@dataclass(frozen=True)
class CycleBank:
    usage: CycleUsage
    banked_in_kwh: Decimal
    billed_kwh: Decimal
    banked_out_kwh: Decimal
    settled_kwh: Decimal = ZERO
    settled_inr: Decimal = ZERO

    @property
    def net_kwh(self) -> Decimal:
        """Import minus export for the cycle (positive: drew more than it sent)."""
        return self.usage.import_kwh - self.usage.export_kwh


def banking_unavailable_reason(table: TariffTable) -> str | None:
    """None when the tariff banks units; otherwise a plain sentence saying why there is no bank."""
    rules = table.export
    if rules.mode == "net_billing":
        return ("Your tariff uses net billing: exported units are credited in rupees on each bill, "
                "so there are no banked units.")
    if rules.mode == "gross_metering":
        return "Your tariff uses gross metering: every unit your panels make is sold, so nothing is banked."
    if rules.mode == "none":
        return "Your tariff does not pay for exported units, so nothing is banked."
    if not rules.bank_units:
        return "Your tariff pays for surplus units on each bill instead of banking them."
    return None


def bank_units(cycles: Sequence[CycleUsage], table: TariffTable, *, opening_kwh: Decimal = ZERO) -> list[CycleBank]:
    """
    Run the bank through `cycles` (oldest first, consecutive), starting from `opening_kwh`.

    Each cycle is netted by the shared calculator: export + units brought in offset import 1:1, the rest is
    banked; on a `settles` cycle the units left are paid at the settlement rate and the bank returns to zero.
    Raises ValueError if the tariff does not bank units.
    """
    reason = banking_unavailable_reason(table)
    if reason is not None:
        raise ValueError(reason)
    out: list[CycleBank] = []
    banked = opening_kwh
    for usage in cycles:
        bill = calculate_bill(MonthlyUsage(import_kwh=usage.import_kwh, export_kwh=usage.export_kwh,
                                           days=max(1, min(usage.days, 62)), banked_units_in=banked,
                                           settle_surplus=usage.settles), table)
        out.append(CycleBank(usage=usage, banked_in_kwh=banked, billed_kwh=bill.billed_units_kwh,
                             banked_out_kwh=bill.banked_units_out_kwh, settled_kwh=bill.surplus_settled_kwh,
                             settled_inr=bill.export_payout_inr))
        banked = bill.banked_units_out_kwh
    return out


# --------------------------------------------------------------------------- position from daily meter totals


@dataclass(frozen=True)
class DailyMeter:
    day: date
    import_kwh: Decimal
    export_kwh: Decimal
    has_data: bool


@dataclass(frozen=True)
class NetMeteringPosition:
    since: date  # the bank is counted from this day
    opening_known: bool  # True when `since` is the settlement-year start (the bank was zero then)
    settlement_month: int
    settlement_year_start: date
    settlement_date: date
    settlement_rate_inr_per_kwh: Decimal
    cycle_start: date
    cycle_end: date
    this_cycle: CycleBank
    past_cycles: list[CycleBank]
    banked_kwh_carried_in: Decimal
    banked_kwh_now: Decimal
    value_at_settlement_inr: Decimal
    days_with_data: int
    days: int
    notes: list[str] = field(default_factory=list)


def _fmt_day(day: date) -> str:
    return f"{day.day} {MONTH_NAMES[day.month][:3]} {day.year}"


def net_metering_position(
    days: Sequence[DailyMeter],
    table: TariffTable,
    *,
    today: date,
    history_start: date,
) -> NetMeteringPosition:
    """
    Banked units as of `today` from daily meter totals.

    `history_start` is the oldest day meter history can exist for (today minus the retention window). The bank is
    counted from max(settlement-year start, history_start); days outside [since, today] are ignored, and days
    without data count as zero. The current cycle is still running, so `banked_kwh_now` is the bank as if the
    bill were made today (it can still fall if the home imports more before the cycle ends).
    """
    rules = table.export
    month = rules.settlement_month
    year_start, settle_on = settlement_year(today, month)
    since = max(year_start, history_start)
    opening_known = since == year_start
    by_day = {d.day: d for d in days if since <= d.day <= today}

    cycles: list[CycleUsage] = []
    for start, end in cycles_between(since, today, table.billing_cycle, month):
        lo, hi = max(start, since), min(end, today)
        span = [by_day.get(lo + timedelta(days=i)) for i in range((hi - lo).days + 1)]
        have = [d for d in span if d is not None and d.has_data]
        cycles.append(CycleUsage(
            start=start, end=end,
            import_kwh=sum((d.import_kwh for d in have), ZERO), export_kwh=sum((d.export_kwh for d in have), ZERO),
            days=len(span), days_with_data=len(have),
        ))
    banks = bank_units(cycles, table)
    current = banks[-1]
    banked_now = current.banked_out_kwh
    value = round_money(banked_now * rules.surplus_settlement_per_kwh)
    total_days = sum(c.days for c in cycles)
    with_data = sum(c.days_with_data for c in cycles)

    notes: list[str] = []
    if opening_known:
        notes.append(f"Counted from {_fmt_day(year_start)}, the start of the settlement year, when the bank "
                     "starts again at zero.")
    else:
        notes.append(f"Volta keeps about {(today - history_start).days + 1} days of meter history, so units banked "
                     f"before {_fmt_day(since)} are not known and are not included. Your DISCOM bill shows the full "
                     "balance.")
    if with_data < total_days:
        notes.append(f"Meter data covers {with_data} of {total_days} days. Days without data count as zero, so the "
                     "real figures may differ.")
    notes.append(f"This billing cycle ends on {_fmt_day(current.usage.end)}. Banked units now are worked out as if "
                 "the bill were made today; importing more before then uses them up.")
    notes.append(f"Value at settlement is an estimate: banked units × ₹{rules.surplus_settlement_per_kwh:.2f} per "
                 f"unit (your tariff's settlement rate, about the DISCOM's average power purchase cost), paid only "
                 f"for units still banked on {_fmt_day(settle_on)}.")
    if month == 3:
        notes.append("Settlement year assumed to run April to March (the financial year), as in Maharashtra. "
                     "Check your DISCOM's net-metering rule.")
    if not table.verified:
        notes.append("Uses your tariff settings, not an official tariff order.")

    return NetMeteringPosition(
        since=since, opening_known=opening_known, settlement_month=month, settlement_year_start=year_start,
        settlement_date=settle_on, settlement_rate_inr_per_kwh=rules.surplus_settlement_per_kwh,
        cycle_start=current.usage.start, cycle_end=current.usage.end, this_cycle=current, past_cycles=banks[:-1],
        banked_kwh_carried_in=current.banked_in_kwh, banked_kwh_now=banked_now, value_at_settlement_inr=value,
        days_with_data=with_data, days=total_days, notes=notes,
    )


def month_name(month: int) -> str:
    return MONTH_NAMES[month]


__all__ = [
    "CycleBank", "CycleUsage", "DailyMeter", "NetMeteringPosition", "bank_units", "banking_unavailable_reason",
    "billing_cycle", "cycles_between", "month_name", "net_metering_position", "settlement_year",
]
