"""The bill estimate of a report, from the Bill & Tariff engine (never computed here)."""
from __future__ import annotations

from decimal import Decimal

from app.agents_platform.agents.bill_tariff import MonthlyUsage, calculate_bill
from app.agents_platform.agents.bill_tariff.home import HOME_SETTINGS_REASON, HomeTariff, select_home_table
from app.agents_platform.agents.bill_tariff.savings import split_by_band
from app.agents_platform.ambient.history import Totals
from app.agents_platform.ambient.reporter.models import BillOut
from app.agents_platform.ambient.reporter.periods import Period

CATEGORY = "residential"
MAX_BILL_DAYS = 62  # `MonthlyUsage.days` ceiling

TOD_SPREAD_NOTE = (
    "Time-of-day rates were applied as if your grid use was spread evenly over the day: readings are kept as daily "
    "totals, so the split by hour is an approximation."
)
GROSS_NOTE = (
    "Your meter is gross metering: the bill prices everything your home used, and the DISCOM pays for all the solar "
    "generated separately."
)


def _d(value: float) -> Decimal:
    return Decimal(str(round(max(0.0, value), 3)))


def estimate_bill(
    *,
    totals: Totals,
    period: Period,
    discom: str | None,
    flat_rate: float | None,
    export_credit: float | None,
    sanctioned_load_kw: float | None,
    banked_units_in: float = 0.0,
    home: HomeTariff | None = None,
    meter_type: str | None = None,
) -> BillOut | None:
    """
    Price the days that have data on the home's own tariff table, the same table Overview's savings and the Bills page
    use (`select_home_table`): telescopic slabs, fixed charge, duty, FAC, time-of-day bands and the export settlement
    (net metering 1:1 with banking, net billing credit, gross metering payout, no export: nothing). Without the home's
    own settings the DISCOM table, the profile's flat rate or the generic table is used, flagged as a fallback.

    `days` is the number of days with data, so fixed charges and slab limits are prorated to the energy that was
    actually measured: a week with five days of readings is billed as five days, not as seven days with two empty ones.
    Every table is `verified: false` (illustrative or user-entered), and the flag is carried to the report.

    `banked_units_in` is the net-metering balance the previous monthly report carried out (0 for a weekly report). The
    tariff engine applies it only when the tariff banks units, and says so in its warnings otherwise.
    """
    if totals.days_with_data <= 0:
        return None
    selection = select_home_table(
        home,
        discom=discom,
        category=CATEGORY,
        on_date=period.end,
        flat_rate=flat_rate,
        flat_export_credit=export_credit or 0,
        meter_type=meter_type,
    )
    table = selection.table
    load_kw = sanctioned_load_kw if sanctioned_load_kw is not None else (
        None if home is None or home.sanctioned_load_kw is None else float(home.sanctioned_load_kw)
    )
    notes: list[str] = []
    if table.export.mode == "gross_metering":
        # A gross meter bills every consumed kWh and buys every generated one (as `bill_tariff.savings` prices it).
        imp, exp = _d(totals.consumption_kwh), _d(totals.solar_kwh)
        notes.append(GROSS_NOTE)
    else:
        imp, exp = _d(totals.import_kwh), _d(totals.export_kwh)
    by_band = split_by_band(table, imp)
    if by_band is not None and any(b.adjust_inr_per_kwh != 0 or b.multiplier != 1 for b in table.tod_bands):
        notes.append(TOD_SPREAD_NOTE)
    usage = MonthlyUsage(
        import_kwh=imp,
        export_kwh=exp,
        days=min(totals.days_with_data, MAX_BILL_DAYS),
        sanctioned_load_kw=None if load_kw is None else Decimal(str(load_kw)),
        banked_units_in=_d(banked_units_in),
        import_by_band=by_band,
    )
    bill = calculate_bill(usage, table)
    return BillOut(
        total_inr=float(bill.total_inr),
        import_kwh=round(totals.import_kwh, 1),
        export_kwh=round(totals.export_kwh, 1),
        days=usage.days,
        tariff_id=bill.tariff_id,
        tariff_discom=bill.tariff_discom,
        tariff_verified=bill.tariff_verified,
        tariff_is_fallback=selection.is_fallback,
        energy_charge_inr=float(bill.energy_charge_inr),
        fixed_charge_inr=float(bill.fixed_charge_inr + bill.sanctioned_load_charge_inr),
        export_credit_inr=float(bill.export_credit_inr),
        banked_units_in_kwh=round(float(usage.banked_units_in), 1),
        banked_units_out_kwh=round(float(bill.banked_units_out_kwh), 1),
        settlement=table.export.mode,
        export_payout_inr=float(bill.export_payout_inr),
        duty_inr=float(bill.duty_inr),
        fuel_adjustment_inr=float(bill.fuel_adjustment_inr),
        tod_adjustment_inr=float(bill.tod_adjustment_inr),
        own_tariff=selection.reason == HOME_SETTINGS_REASON,
        notes=notes,
    )
