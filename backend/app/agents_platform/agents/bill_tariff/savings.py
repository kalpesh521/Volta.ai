"""
What solar saved a home on one day, in rupees, priced on the home's own tariff by the shared calculator.

Definition (the one Overview, the daily summary text and Suryaa's chat all use):

    savings = bill_without_solar(all load bought from the grid) - bill_with_solar(metered import, export)

Both bills are priced on the same table, so the fixed charge cancels and what remains is the energy,
ToD, FAC and duty the solar avoided, plus what exports earned under the home's settlement mode:

* net metering  exports offset imports 1:1 inside the cycle; units still banked are valued at the
                annual surplus settlement rate (about the APPC), never at the retail rate.
* net billing   exports are credited at the export rate, down to the bill's minimum charge.
* gross meter   every generated kWh is sold at the feed-in rate and all load is bought.
* no export     exports earn nothing.

Battery losses are not modelled separately because they do not need to be: import and export are metered, so
solar that went through the battery and came back 10% smaller simply shows up as less avoided import.

A day is priced as its share of a billing cycle. With `month_to_date` (the kWh of the earlier days of this
cycle) the day is priced at the MARGINAL slab: bill(cycle so far + today) - bill(cycle so far). Without it the day
is scaled to a full cycle and divided back (each day is assumed typical of its cycle).

ToD: a day total has no hourly split, so import is spread over the day by each band's share of the hours,
and the solar the home used itself is placed in the band in force at 12:30 (the middle of the solar day).
Import is the same in both bills, so the approximation only touches the kWh the solar actually displaced.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from app.agents_platform.agents.bill_tariff.calculator import ZERO, calculate_bill
from app.agents_platform.agents.bill_tariff.models import (
    MINUTES_PER_DAY,
    BillBreakdown,
    MonthlyUsage,
    TariffTable,
    round_money,
)

SOLAR_MIDDAY_MINUTE = 12 * 60 + 30
METHOD = "bill_without_solar_minus_bill_with_solar"


@dataclass(frozen=True)
class DayEnergy:
    """Metered kWh for one day (or a sum of days)."""

    solar_kwh: Decimal
    load_kwh: Decimal
    import_kwh: Decimal
    export_kwh: Decimal

    @classmethod
    def of(cls, *, solar: float, load: float, imported: float, exported: float) -> "DayEnergy":
        def d(v: float) -> Decimal:
            return Decimal(str(round(max(0.0, float(v)), 6)))

        return cls(d(solar), d(load), d(imported), d(exported))

    def plus(self, other: "DayEnergy") -> "DayEnergy":
        return DayEnergy(self.solar_kwh + other.solar_kwh, self.load_kwh + other.load_kwh,
                         self.import_kwh + other.import_kwh, self.export_kwh + other.export_kwh)

    def scaled(self, factor: Decimal) -> "DayEnergy":
        return DayEnergy(self.solar_kwh * factor, self.load_kwh * factor, self.import_kwh * factor, self.export_kwh * factor)


@dataclass(frozen=True)
class SolarSavings:
    amount_inr: Decimal
    bill_without_solar_inr: Decimal
    bill_with_solar_inr: Decimal
    priced_days: int
    marginal: bool
    method: str = METHOD


def band_minutes(table: TariffTable) -> dict[str, int]:
    return {b.name: sum(e - s for s, e in b.intervals()) for b in table.tod_bands}


def split_by_band(table: TariffTable, spread_kwh: Decimal, midday_kwh: Decimal = ZERO) -> dict[str, Decimal] | None:
    """`spread_kwh` spread over the day by band hours, plus `midday_kwh` in the band in force at 12:30."""
    if not table.tod_bands:
        return None
    minutes = band_minutes(table)
    out = {name: spread_kwh * Decimal(m) / Decimal(MINUTES_PER_DAY) for name, m in minutes.items()}
    midday = table.band_at(SOLAR_MIDDAY_MINUTE)
    if midday is not None and midday_kwh:
        out[midday.name] += midday_kwh
    # Make the parts add up exactly to the total so MonthlyUsage's consistency check holds.
    drift = spread_kwh + midday_kwh - sum(out.values(), ZERO)
    first = next(iter(out))
    out[first] += drift
    return out


def _usage(table: TariffTable, energy: DayEnergy, *, with_solar: bool, days: int,
           sanctioned_load_kw: Decimal | None) -> MonthlyUsage:
    load = max(energy.load_kwh, energy.import_kwh)
    if not with_solar:
        imp, exp, spread, midday = load, ZERO, energy.import_kwh, load - energy.import_kwh
    elif table.export.mode == "gross_metering":
        # A gross meter sells every generated kWh and bills every consumed kWh.
        imp, exp, spread, midday = load, energy.solar_kwh, energy.import_kwh, load - energy.import_kwh
    else:
        imp, exp, spread, midday = energy.import_kwh, energy.export_kwh, energy.import_kwh, ZERO
    return MonthlyUsage(
        import_kwh=imp, export_kwh=exp, days=days, sanctioned_load_kw=sanctioned_load_kw,
        import_by_band=split_by_band(table, spread, midday),
    )


def net_cost(bill: BillBreakdown, table: TariffTable) -> Decimal:
    """What a bill really costs the home: total, minus payouts, minus banked units at the settlement rate."""
    banked_value = bill.banked_units_out_kwh * table.export.surplus_settlement_per_kwh
    return bill.total_inr - bill.export_payout_inr - banked_value


def _cost(table: TariffTable, energy: DayEnergy, *, with_solar: bool, days: int, load_kw: Decimal | None) -> Decimal:
    return net_cost(calculate_bill(_usage(table, energy, with_solar=with_solar, days=days, sanctioned_load_kw=load_kw), table), table)


def daily_solar_savings(
    day: DayEnergy,
    table: TariffTable,
    *,
    sanctioned_load_kw: Decimal | None = None,
    month_to_date: DayEnergy | None = None,
) -> SolarSavings:
    """Rupees solar saved on `day` (see the module docstring for the definition)."""
    n = table.cycle_days
    if month_to_date is not None:
        after = month_to_date.plus(day)
        wo = _cost(table, after, with_solar=False, days=n, load_kw=sanctioned_load_kw) - _cost(
            table, month_to_date, with_solar=False, days=n, load_kw=sanctioned_load_kw)
        w = _cost(table, after, with_solar=True, days=n, load_kw=sanctioned_load_kw) - _cost(
            table, month_to_date, with_solar=True, days=n, load_kw=sanctioned_load_kw)
        return SolarSavings(round_money(wo - w), round_money(wo), round_money(w), n, True)
    cycle = day.scaled(Decimal(n))
    wo = _cost(table, cycle, with_solar=False, days=n, load_kw=sanctioned_load_kw)
    w = _cost(table, cycle, with_solar=True, days=n, load_kw=sanctioned_load_kw)
    return SolarSavings(round_money((wo - w) / n), round_money(wo / n), round_money(w / n), n, False)


def self_use_value(
    typical_day: DayEnergy,
    shift_kwh: Decimal,
    table: TariffTable,
    *,
    sanctioned_load_kw: Decimal | None = None,
) -> Decimal:
    """
    Rupees saved by using `shift_kwh` of solar surplus at home on one day, instead of exporting (or curtailing) it and
    buying the same energy from the grid later. Priced at the margin of a typical billing cycle on the home's table:

        cost(cycle of typical days) - cost(same cycle with one day's import and export both `shift_kwh` lower)

    What the settlement mode makes of it (the calculator decides, nothing is special-cased here):

    * net metering  ~0: billed units are import - export either way, and the banked surplus does not change.
    * net billing   the retail price of the avoided import (slab, FAC, duty) minus the export credit given up.
    * no export     the retail price of the avoided import (the surplus would have been curtailed).
    * gross meter   0: every generated kWh is sold and every consumed kWh is bought whatever the timing.

    The shift is capped at the day's import (a home cannot avoid more than it buys). On a day with a forecast surplus
    the home exports at least that surplus where export is allowed, so the typical day's export is raised to it.
    """
    shift = min(max(shift_kwh, ZERO), typical_day.import_kwh)
    if shift <= 0:
        return ZERO
    exports = table.export.mode != "none"
    base = DayEnergy(
        typical_day.solar_kwh, typical_day.load_kwh, typical_day.import_kwh,
        max(typical_day.export_kwh, shift_kwh) if exports else typical_day.export_kwh,
    )
    shifted = DayEnergy(base.solar_kwh, base.load_kwh, base.import_kwh - shift, max(ZERO, base.export_kwh - shift))
    n = table.cycle_days
    usual = _cost(table, base.scaled(Decimal(n)), with_solar=True, days=n, load_kw=sanctioned_load_kw)
    acted = _cost(table, base.scaled(Decimal(n - 1)).plus(shifted), with_solar=True, days=n, load_kw=sanctioned_load_kw)
    return round_money(usual - acted)
