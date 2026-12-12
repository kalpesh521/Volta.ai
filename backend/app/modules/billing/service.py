"""
Bill check and upgrade what-if for one home.

Both read the home's meter data through `EnergyService` (daily and hourly aggregates), take the tariff from the
grid config (`energy.insights.tariff_from_system`, which builds the engine table) and price with the shared
calculator. The pure parts (`compare_bill`, `meter_profile`) take plain values so they are tested without a database.
"""
from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from app.agents_platform.agents.bill_tariff.banking import (
    CycleBank,
    DailyMeter,
    banking_unavailable_reason,
    net_metering_position,
    settlement_year,
)
from app.agents_platform.agents.bill_tariff.calculator import calculate_bill
from app.agents_platform.agents.bill_tariff.investment import (
    TYPICAL_LOAD_SHAPE,
    HomeEnergyProfile,
    WhatIfAssumptions,
    WhatIfInput,
    run_what_if,
    yield_for_location,
)
from app.agents_platform.agents.bill_tariff.models import MonthlyUsage, TariffTable, round_money
from app.agents_platform.agents.bill_tariff.tables import default_registry
from app.agents_platform.agents.bill_tariff.usage import usage_from_bill
from app.core.config import settings
from app.core.exceptions import AppError
from app.modules.billing.schemas import (
    BillCheckLine,
    BillCheckOut,
    CycleBoundsOut,
    NetMeteringCoverage,
    NetMeteringCycleOut,
    NetMeteringOut,
    WhatIfIn,
    WhatIfOut,
)
from app.modules.energy.insights import tariff_from_system
from app.modules.energy.profile import solar_capacity_kwp
from app.modules.energy.schemas import DailySummaryOut
from app.modules.energy.service import EnergyService
from app.modules.knowledge.bills import BillFields, extract_bill_fields
from app.modules.knowledge.enums import UserDocType
from app.modules.knowledge.errors import KnowledgeNotFoundError
from app.modules.knowledge.extract import extract_pages
from app.modules.knowledge.service import KnowledgeService
from app.modules.onboarding.enums import SystemType
from app.modules.onboarding.models import SolarSystem
from app.modules.onboarding.repository import OnboardingRepository

IST = ZoneInfo("Asia/Kolkata")
MAX_RANGE_DAYS = 31
MAX_BILL_PERIOD_DAYS = 62
LOAD_WINDOW_DAYS = 30
MIN_LOAD_DAYS = 7
SHAPE_SAMPLE_DAYS = 7
MIN_BILL_COVERAGE = Decimal("0.8")
FLAG_MIN_INR = Decimal(100)
FLAG_SHARE = Decimal("0.05")
TYPICAL_MONTHLY_LOAD_KWH = Decimal(250)


class WhatIfUnavailableError(AppError):
    status_code = 409
    code = "what_if_unavailable"


# --------------------------------------------------------------------------- pure helpers


@dataclass(frozen=True)
class MeterPeriod:
    """Metered kWh over a bill period (missing days scaled up pro rata, see `days_with_data`)."""

    period_from: date
    period_to: date
    days: int
    days_with_data: int
    import_kwh: Decimal
    export_kwh: Decimal
    import_by_band: dict[str, Decimal] | None = None


def complete_days(days: list[DailySummaryOut]) -> list[DailySummaryOut]:
    """Days the meter covered well enough to count (not partial, with readings)."""
    return [d for d in days if d.reading_count > 0 and not d.is_partial]


def band_shares(table: TariffTable, hourly: list[list[tuple[int, float]]]) -> dict[str, Decimal] | None:
    """Share of import in each ToD band from sample days of (hour, import kWh)."""
    if not table.tod_bands:
        return None
    totals = {b.name: 0.0 for b in table.tod_bands}
    for day in hourly:
        for hour, kwh in day:
            band = table.band_at(hour * 60 + 30)
            if band is not None:
                totals[band.name] += max(0.0, kwh)
    whole = sum(totals.values())
    if whole <= 0:
        return None
    return {name: Decimal(str(value / whole)) for name, value in totals.items()}


def split_import(total: Decimal, shares: dict[str, Decimal] | None) -> dict[str, Decimal] | None:
    if shares is None:
        return None
    parts = {name: (total * share).quantize(Decimal("0.001")) for name, share in shares.items()}
    first = next(iter(parts))
    parts[first] += total - sum(parts.values(), Decimal(0))
    return parts


def _f(value: Decimal | float | None) -> float | None:
    return None if value is None else round(float(value), 2)


def _units_note(what: str, on_bill: float | None, metered: Decimal) -> str | None:
    if on_bill is None:
        return None
    meter = float(metered)
    if abs(on_bill - meter) <= max(5.0, 0.1 * max(on_bill, meter)):
        return None
    return f"The bill shows {on_bill:g} {what} units; your meter recorded about {meter:.0f}."


def compare_bill(
    *,
    document_id: str,
    household_id: str | None,
    fields: BillFields,
    meter: MeterPeriod | None,
    table: TariffTable | None,
    sanctioned_load_kw: Decimal | None,
) -> BillCheckOut:
    """Expected bill from the meter vs the bill's amount. Flags only a gap above max(Rs 100, 5%)."""
    base = dict(
        document_id=document_id, household_id=household_id, bill_amount_inr=fields.amount_inr,
        period_from=fields.billing_period_from, period_to=fields.billing_period_to,
        bill_import_kwh=fields.import_units_kwh, bill_export_kwh=fields.export_units_kwh, bill_units_kwh=fields.units_kwh,
    )
    if table is None:
        return BillCheckOut(**base, status="no_tariff", flagged=False,
                            message="This home has no grid tariff, so there is no bill to check.")
    if fields.amount_inr is None or fields.billing_period_from is None or fields.billing_period_to is None:
        missing = [label for label, value in (("the amount payable", fields.amount_inr),
                                              ("the billing period", fields.billing_period_from)) if value is None]
        return BillCheckOut(**base, status="unreadable", flagged=False, tariff_verified=table.verified,
                            message=f"Volta could not read {' or '.join(missing)} on this bill, so it cannot check it.")
    if meter is None or Decimal(meter.days_with_data) < MIN_BILL_COVERAGE * meter.days:
        have = 0 if meter is None else meter.days_with_data
        days = (fields.billing_period_to - fields.billing_period_from).days + 1
        return BillCheckOut(**base, status="not_enough_data", flagged=False, tariff_verified=table.verified,
                            period_days=days, days_with_data=have,
                            message=f"Volta has meter data for {have} of the {days} days on this bill, not enough to check it.")

    usage = MonthlyUsage(
        import_kwh=meter.import_kwh, export_kwh=meter.export_kwh, import_by_band=meter.import_by_band,
        days=min(meter.days, MAX_BILL_PERIOD_DAYS), sanctioned_load_kw=sanctioned_load_kw,
    )
    expected = calculate_bill(usage, table)
    amount = Decimal(str(fields.amount_inr))
    difference = round_money(amount - expected.total_inr)
    threshold = round_money(max(FLAG_MIN_INR, expected.total_inr * FLAG_SHARE))
    flagged = abs(difference) > threshold

    notes = [n for n in (
        _units_note("import", fields.import_units_kwh, meter.import_kwh),
        _units_note("export", fields.export_units_kwh, meter.export_kwh),
        _units_note("billed", fields.units_kwh if fields.import_units_kwh is None else fields.net_units_kwh,
                    expected.billed_units_kwh),
    ) if n]
    fixed_expected = expected.fixed_charge_inr + expected.sanctioned_load_charge_inr
    if fields.fixed_charge_inr is not None and abs(Decimal(str(fields.fixed_charge_inr)) - fixed_expected) > 20:
        notes.append(f"The bill's fixed charge is Rs {fields.fixed_charge_inr:,.2f}; your tariff settings give Rs {fixed_expected:,.2f}. "
                     "Check the sanctioned load and fixed charge in Tariff settings.")
    if fields.electricity_duty_inr is not None and abs(Decimal(str(fields.electricity_duty_inr)) - expected.duty_inr) > 20:
        notes.append(f"The bill's electricity duty is Rs {fields.electricity_duty_inr:,.2f}; Volta expected Rs {expected.duty_inr:,.2f}.")
    if meter.days_with_data < meter.days:
        notes.append(f"Meter data covers {meter.days_with_data} of {meter.days} days; the missing days were filled in pro rata.")
    if table.export.mode == "net_metering":
        notes.append("Units banked from earlier months are not known to Volta, so they are not applied; they would lower the bill.")
    if flagged and not any("units" in n or "fixed charge" in n or "duty" in n for n in notes):
        notes.append("Units and charges match your meter and tariff, so the gap may be arrears, a deposit, meter rent "
                     "or a past adjustment. Look for those lines on the bill.")
    if not table.verified:
        notes.append("Expected amount uses your tariff settings, not an official tariff order.")

    if flagged:
        direction = "higher" if difference > 0 else "lower"
        message = (f"Your bill is Rs {abs(difference):,.0f} {direction} than Volta expected from your meter. "
                   "Worth a closer look.")
    else:
        message = "Your bill matches what your meter and tariff predict."
    return BillCheckOut(
        **base, status="review" if flagged else "ok", flagged=flagged, message=message,
        expected_amount_inr=float(expected.total_inr), difference_inr=float(difference), threshold_inr=float(threshold),
        period_days=meter.days, days_with_data=meter.days_with_data,
        meter_import_kwh=_f(meter.import_kwh), meter_export_kwh=_f(meter.export_kwh),
        expected_lines=[BillCheckLine(label=ln.label, amount_inr=float(ln.amount_inr),
                                      units_kwh=_f(ln.units_kwh), rate=_f(ln.rate)) for ln in expected.lines],
        explanations=notes, tariff_verified=table.verified,
    )


def meter_profile(days: list[DailySummaryOut], hourly_load: list[list[float]]) -> tuple[Decimal, list[Decimal] | None] | None:
    """(monthly load kWh, 24-hour shape) from recent complete days, or None with fewer than `MIN_LOAD_DAYS`."""
    good = complete_days(days)
    if len(good) < MIN_LOAD_DAYS:
        return None
    per_day = sum(d.home_consumption_kwh for d in good) / len(good)
    shape = None
    if hourly_load:
        sums = [sum(day[h] for day in hourly_load) for h in range(24)]
        if sum(sums) > 0:
            shape = [Decimal(str(round(v, 6))) for v in sums]
    return Decimal(str(round(per_day * 30, 1))), shape


def _kwh(value: Decimal) -> float:
    return round(float(value), 2)


def _cycle_out(bank: CycleBank) -> NetMeteringCycleOut:
    u = bank.usage
    return NetMeteringCycleOut(
        start=u.start, end=u.end, import_kwh=_kwh(u.import_kwh), export_kwh=_kwh(u.export_kwh), net_kwh=_kwh(bank.net_kwh),
        banked_kwh_in=_kwh(bank.banked_in_kwh), banked_kwh_out=_kwh(bank.banked_out_kwh), billed_kwh=_kwh(bank.billed_kwh),
        days=u.days, days_with_data=u.days_with_data,
    )


def daily_meter(days: list[DailySummaryOut]) -> list[DailyMeter]:
    """Daily import/export for the bank. A day counts when it has readings (a part day's readings are real kWh)."""
    return [
        DailyMeter(d.date, Decimal(str(round(max(0.0, d.grid_import_kwh), 3))),
                   Decimal(str(round(max(0.0, d.grid_export_kwh), 3))), d.reading_count > 0)
        for d in days
    ]


def net_metering_out(household_id: str, table: TariffTable | None, days: list[DailySummaryOut], *, today: date,
                     history_start: date, as_of: datetime) -> NetMeteringOut:
    """The `/energy/me/net-metering` body from a tariff and daily meter totals (pure: no database)."""
    if table is None:
        return NetMeteringOut(household_id=household_id, applicable=False, as_of=as_of,
                              reason="This home has no grid tariff, so there are no banked units.")
    mode = "no_export" if table.export.mode == "none" else table.export.mode
    reason = banking_unavailable_reason(table)
    if reason is not None:
        return NetMeteringOut(household_id=household_id, applicable=False, reason=reason, settlement_mode=mode,
                              tariff_verified=table.verified, as_of=as_of)
    pos = net_metering_position(daily_meter(days), table, today=today, history_start=history_start)
    return NetMeteringOut(
        household_id=household_id, applicable=True, settlement_mode=mode, billing_cycle=table.billing_cycle,
        cycle=CycleBoundsOut(start=pos.cycle_start, end=pos.cycle_end), this_cycle=_cycle_out(pos.this_cycle),
        past_cycles=[_cycle_out(c) for c in pos.past_cycles],
        banked_kwh_carried_in=_kwh(pos.banked_kwh_carried_in), banked_kwh_now=_kwh(pos.banked_kwh_now),
        settlement_rate_inr_per_kwh=float(pos.settlement_rate_inr_per_kwh),
        value_at_settlement_inr=float(pos.value_at_settlement_inr), settlement_month=pos.settlement_month,
        settlement_year_start=pos.settlement_year_start, settlement_date=pos.settlement_date, since=pos.since,
        opening_known=pos.opening_known, coverage=NetMeteringCoverage(days_with_data=pos.days_with_data, days=pos.days),
        notes=pos.notes, tariff_verified=table.verified, as_of=as_of,
    )


# --------------------------------------------------------------------------- service


class BillingService:
    def __init__(self, energy: EnergyService, knowledge: KnowledgeService, onboarding: OnboardingRepository) -> None:
        self._energy = energy
        self._knowledge = knowledge
        self._onboarding = onboarding

    async def _days(self, system: SolarSystem, start: date, end: date) -> list[DailySummaryOut]:
        out: list[DailySummaryOut] = []
        cursor = start
        while cursor <= end:
            stop = min(end, cursor + timedelta(days=MAX_RANGE_DAYS - 1))
            rng = await self._energy.get_daily_range(system.household_id, cursor, stop, system=system)
            out.extend(rng.days)
            cursor = stop + timedelta(days=1)
        return out

    async def _hourly(self, system: SolarSystem, days: list[date]) -> list[list[tuple[int, float, float]]]:
        """(hour, import kWh, load kWh) for each sample day."""
        out = []
        for day in days:
            summary = await self._energy.get_hourly(system.household_id, day=day, system=system, empty_if_no_data=True)
            buckets = summary.buckets
            out.append([(i, b.grid_import_kwh, b.home_consumption_kwh) for i, b in enumerate(buckets[:24])])
        return out

    @staticmethod
    def _sample(days: list[DailySummaryOut]) -> list[date]:
        good = complete_days(days)
        if len(good) <= SHAPE_SAMPLE_DAYS:
            return [d.date for d in good]
        step = len(good) / SHAPE_SAMPLE_DAYS
        return [good[int(i * step)].date for i in range(SHAPE_SAMPLE_DAYS)]

    # --- what-if

    async def what_if(self, system: SolarSystem, body: WhatIfIn) -> WhatIfOut:
        home = tariff_from_system(system)
        if body.tariff_preset:
            table = next((t for t in default_registry().tables if t.id == body.tariff_preset and t.preset_label), None)
            if table is None:
                raise AppError("Unknown tariff preset.", code="unknown_tariff_preset")
            label = table.preset_label or table.discom
        elif home.table is not None:
            table, label = home.table, "Your tariff settings"
        else:
            raise WhatIfUnavailableError("The what-if prices your grid bill, so it needs a home connected to the grid.")

        today = datetime.now(IST).date()
        days = await self._days(system, today - timedelta(days=LOAD_WINDOW_DAYS), today - timedelta(days=1))
        hourly = await self._hourly(system, self._sample(days))
        measured = meter_profile(days, [[load for _, _, load in day] for day in hourly])
        if measured is not None:
            monthly_load, shape = measured
            source = f"your meter over the last {len(complete_days(days))} complete days"
        elif system.avg_monthly_bill:
            usage, _ = usage_from_bill(table, Decimal(str(system.avg_monthly_bill)))
            monthly_load, shape = usage.import_kwh, None
            source = "the average monthly bill you gave at setup"
        else:
            monthly_load, shape = TYPICAL_MONTHLY_LOAD_KWH, None
            source = "a typical Indian home (no meter data or bill on file yet)"
        yield_value, city = yield_for_location(system.location)
        battery = system.battery_config if system.system_type != SystemType.ON_GRID.value else None
        grid = system.grid_config
        profile = HomeEnergyProfile(
            existing_kwp=Decimal(str(solar_capacity_kwp(system.panel_type, system.panel_qty))),
            existing_battery_kwh=Decimal(str(battery.battery_capacity_kwh)) if battery else Decimal(0),
            has_hybrid_inverter=system.system_type == SystemType.HYBRID.value,
            sanctioned_load_kw=Decimal(str(grid.sanctioned_load_kw)) if grid else None,
            monthly_load_kwh=monthly_load,
            load_source=source,
            load_shape=shape or [Decimal(str(v)) for v in TYPICAL_LOAD_SHAPE],
            yield_kwh_per_kwp_year=Decimal(yield_value),
            yield_source=f"typical for {city}" if city else "an Indian average; add your city in setup for a closer figure",
        )
        overrides = {k: v for k, v in (("panel_cost_per_kwp_inr", body.panel_cost_per_kwp_inr),
                                       ("battery_cost_per_kwh_inr", body.battery_cost_per_kwh_inr)) if v is not None}
        result = run_what_if(
            table, profile,
            WhatIfInput(added_kwp=body.added_kwp, added_battery_kwh=body.added_battery_kwh, apply_subsidy=body.apply_subsidy),
            WhatIfAssumptions(**overrides),
        )
        return WhatIfOut.build(
            result, household_id=system.household_id, tariff_label=label,
            existing_kwp=float(profile.existing_kwp), existing_battery_kwh=float(profile.existing_battery_kwh),
            sanctioned_load_kw=_f(profile.sanctioned_load_kw), monthly_load_kwh=float(monthly_load),
            yield_kwh_per_kwp_year=float(yield_value),
        )

    # --- net-metering bank

    async def net_metering(self, system: SolarSystem, now: datetime | None = None) -> NetMeteringOut:
        """Banked units for a net-metering home, from the daily meter totals Volta still holds."""
        at = (now or datetime.now(IST)).astimezone(IST)
        today = at.date()
        history_start = today - timedelta(days=settings.TIMESCALE_RETENTION_DAYS - 1)
        table = tariff_from_system(system).table
        days: list[DailySummaryOut] = []
        if table is not None and banking_unavailable_reason(table) is None:
            year_start, _ = settlement_year(today, table.export.settlement_month)
            days = await self._days(system, max(year_start, history_start), today)
        return net_metering_out(system.household_id, table, days, today=today, history_start=history_start, as_of=at)

    # --- bill check

    async def _system_for(self, user_id: uuid.UUID, household_id: str | None) -> SolarSystem | None:
        if household_id:
            system = await self._onboarding.get_system_by_household(household_id)
            if system is None or system.user_id != user_id:
                raise KnowledgeNotFoundError()
            return system
        return await self._onboarding.get_primary_system(user_id)

    async def check_bill(self, user_id: uuid.UUID, document_id: uuid.UUID) -> BillCheckOut:
        document = await self._knowledge.file_for_user(user_id, document_id)
        if document.doc_type != UserDocType.ELECTRICITY_BILL.value:
            raise AppError("Only an electricity bill can be checked.", code="not_a_bill")
        system = await self._system_for(user_id, document.household_id)
        data, _, filename = self._knowledge.read_file(document)
        try:
            pages = await asyncio.to_thread(extract_pages, filename, data)
        except Exception:  # an unreadable file is a result, not a server error
            pages = []
        fields = extract_bill_fields("\n".join(page.text for page in pages))
        home = tariff_from_system(system)
        household = system.household_id if system else None
        meter = None
        if home.table is not None and system is not None and fields.billing_period_from and fields.billing_period_to:
            meter = await self._meter_period(system, home.table, fields.billing_period_from, fields.billing_period_to)
        grid = system.grid_config if system else None
        return compare_bill(
            document_id=str(document.id), household_id=household, fields=fields, meter=meter, table=home.table,
            sanctioned_load_kw=Decimal(str(grid.sanctioned_load_kw)) if grid else None,
        )

    async def _meter_period(self, system: SolarSystem, table: TariffTable, start: date, end: date) -> MeterPeriod | None:
        period_days = (end - start).days + 1
        if period_days > MAX_BILL_PERIOD_DAYS:
            return None
        days = await self._days(system, start, end)
        good = complete_days(days)
        if not good:
            return MeterPeriod(start, end, period_days, 0, Decimal(0), Decimal(0))
        scale = Decimal(period_days) / Decimal(len(good))
        imported = Decimal(str(round(sum(d.grid_import_kwh for d in good), 3))) * scale
        exported = Decimal(str(round(sum(d.grid_export_kwh for d in good), 3))) * scale
        shares = None
        if table.tod_bands:
            hourly = await self._hourly(system, self._sample(days))
            shares = band_shares(table, [[(h, imp) for h, imp, _ in day] for day in hourly])
        imported = imported.quantize(Decimal("0.001"))
        return MeterPeriod(start, end, period_days, len(good), imported, exported.quantize(Decimal("0.001")),
                           split_import(imported, shares))
