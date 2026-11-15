"""The bill estimate of a report, from the Bill & Tariff engine (never computed here)."""
from __future__ import annotations

from decimal import Decimal

from app.agents_platform.agents.bill_tariff import MonthlyUsage, calculate_bill, table_for
from app.agents_platform.ambient.history import Totals
from app.agents_platform.ambient.reporter.models import BillOut
from app.agents_platform.ambient.reporter.periods import Period

CATEGORY = "residential"
MAX_BILL_DAYS = 62  # `MonthlyUsage.days` ceiling


def estimate_bill(
    *,
    totals: Totals,
    period: Period,
    discom: str | None,
    flat_rate: float | None,
    export_credit: float | None,
    sanctioned_load_kw: float | None,
) -> BillOut | None:
    """
    Price the metered import and export of the days that have data, on the tariff in force on the period's last day.

    `days` is the number of days with data, so fixed charges and slab limits are prorated to the energy that was
    actually measured: a week with five days of readings is billed as five days, not as seven days with two empty ones.
    The tables are illustrative (`verified: false`), and the flag is carried to the report.
    """
    if totals.days_with_data <= 0:
        return None
    selection = table_for(
        discom, CATEGORY, period.end, flat_rate=flat_rate, flat_export_credit=export_credit or 0
    )
    usage = MonthlyUsage(
        import_kwh=Decimal(str(round(totals.import_kwh, 3))),
        export_kwh=Decimal(str(round(totals.export_kwh, 3))),
        days=min(totals.days_with_data, MAX_BILL_DAYS),
        sanctioned_load_kw=None if sanctioned_load_kw is None else Decimal(str(sanctioned_load_kw)),
    )
    bill = calculate_bill(usage, selection.table)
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
        fixed_charge_inr=float(bill.fixed_charge_inr),
        export_credit_inr=float(bill.export_credit_inr),
    )
