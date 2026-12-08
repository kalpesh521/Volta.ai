"""
Upgrade what-if for one home: add panels and/or a battery, price the new monthly bill on the home's tariff with
the shared calculator, and project 25 years of cash flow (payback, NPV, IRR).

Method, in order (every assumption is a field of `WhatIfAssumptions` and is listed in the result as a sentence):

1. A typical day. Load = the home's monthly load / 30 spread over 24 hours by its own hourly shape (from meter
   data) or a typical Indian home shape. Generation = kWp x the location's annual yield / 365, spread over daylight
   by a bell curve. Each hour, solar serves the load first; a battery charges from the surplus and discharges into
   later deficits (two days are run so the night starts with the battery state the evening left), losing the
   round-trip efficiency. What is left is import or export, hour by hour.
2. A month = the typical day x the cycle's days, split by ToD band by the hour each kWh flowed. Priced with
   `calculate_bill`, so slabs, fixed charge, duty, FAC, ToD windows and the export settlement mode all apply.
   Net-metering surplus that stays banked is valued at the annual settlement rate (APPC), never at retail.
3. Three homes are priced: today's system, today's + the added panels, and that + the added battery. Panels save
   (1) - (2); the battery saves (2) - (3). That is why a battery under pure net metering without ToD saves about
   nothing (it can only lose its round-trip losses), and why self-use of added panels is computed from the hourly
   overlap instead of a fixed share.
4. 25 years: generation falls by the degradation rate each year, every rupee figure rises with the tariff
   escalation, O&M is charged yearly, the inverter is replaced in year 12 and the battery in year 10.

The PM Surya Ghar subsidy (Rs 30,000/kW for the first 2 kW, Rs 18,000 for the 3rd kW, capped at Rs 78,000) is for a
FIRST rooftop installation and covers panels only, never batteries.
"""
from __future__ import annotations

import math
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from app.agents_platform.agents.bill_tariff.calculator import ZERO, calculate_bill
from app.agents_platform.agents.bill_tariff.models import BillBreakdown, MonthlyUsage, TariffTable, round_money
from app.agents_platform.agents.bill_tariff.savings import net_cost

HOURS = 24
DAYS_PER_YEAR = Decimal(365)
SUNRISE_HOUR, SUNSET_HOUR = 6.0, 18.5
PM_SURYA_GHAR_TIERS = ((Decimal(2), Decimal(30000)), (Decimal(1), Decimal(18000)))
PM_SURYA_GHAR_CAP = Decimal(78000)

# Typical Indian home: a morning peak, a low midday, and the evening peak (fans, lights, TV, cooking, AC).
TYPICAL_LOAD_SHAPE = (
    2.6, 2.3, 2.1, 2.0, 2.0, 2.6, 4.0, 5.2, 5.0, 4.2, 3.6, 3.4,
    3.4, 3.4, 3.3, 3.5, 4.0, 4.8, 6.0, 7.0, 7.2, 6.4, 4.8, 3.4,
)

# Annual AC yield per installed kWp (kWh/kWp/yr) by city: typical planning figures for south-facing rooftop PV.
CITY_YIELDS: tuple[tuple[str, int], ...] = (
    ("jaipur", 1550), ("jodhpur", 1600), ("ahmedabad", 1550), ("gandhinagar", 1550), ("surat", 1500),
    ("pune", 1450), ("nashik", 1450), ("nagpur", 1450), ("mumbai", 1350), ("thane", 1350),
    ("bengaluru", 1400), ("bangalore", 1400), ("mysuru", 1450), ("chennai", 1450), ("coimbatore", 1450),
    ("hyderabad", 1500), ("delhi", 1450), ("noida", 1450), ("gurugram", 1450), ("gurgaon", 1450),
    ("lucknow", 1400), ("bhopal", 1500), ("indore", 1500), ("kolkata", 1300), ("bhubaneswar", 1350),
    ("kochi", 1300), ("thiruvananthapuram", 1350), ("chandigarh", 1450), ("guwahati", 1250), ("patna", 1350),
)
DEFAULT_YIELD = 1400

Money = Annotated[Decimal, Field(ge=0, le=10_000_000, allow_inf_nan=False)]
Share = Annotated[Decimal, Field(ge=0, le=1, allow_inf_nan=False)]


def yield_for_location(location: str | None) -> tuple[int, str | None]:
    """(kWh per kWp per year, matched city or None)."""
    text = (location or "").lower()
    for city, value in CITY_YIELDS:
        if city in text:
            return value, city.capitalize()
    return DEFAULT_YIELD, None


class WhatIfAssumptions(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    panel_cost_per_kwp_inr: Money = Decimal(52000)
    battery_cost_per_kwh_inr: Money = Decimal(25000)
    hybrid_inverter_upgrade_inr: Money = Decimal(60000)
    battery_usable_share: Share = Decimal("0.9")
    battery_round_trip_efficiency: Share = Decimal("0.9")
    degradation_per_year: Share = Decimal("0.005")
    tariff_escalation_per_year: Share = Decimal("0.03")
    om_share_of_panel_cost_per_year: Share = Decimal("0.01")
    inverter_replacement_year: int = 12
    inverter_replacement_per_kwp_inr: Money = Decimal(8000)
    battery_replacement_year: int = 10
    battery_replacement_share_of_cost: Share = Decimal("0.7")
    discount_rate: Share = Decimal("0.08")
    years: Annotated[int, Field(ge=5, le=30)] = 25


class HomeEnergyProfile(BaseModel):
    """What the what-if needs to know about the home today."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    existing_kwp: Annotated[Decimal, Field(ge=0)]
    existing_battery_kwh: Annotated[Decimal, Field(ge=0)] = ZERO
    has_hybrid_inverter: bool = False
    sanctioned_load_kw: Decimal | None = None
    monthly_load_kwh: Annotated[Decimal, Field(ge=0)]
    load_source: str
    load_shape: Annotated[list[Decimal], Field(min_length=HOURS, max_length=HOURS)] | None = None
    yield_kwh_per_kwp_year: Annotated[Decimal, Field(gt=0, le=2500)]
    yield_source: str


class WhatIfInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    added_kwp: Annotated[Decimal, Field(ge=0, le=50)] = ZERO
    added_battery_kwh: Annotated[Decimal, Field(ge=0, le=60)] = ZERO
    apply_subsidy: bool = False


class CashFlowYear(BaseModel):
    year: int
    savings_inr: Decimal
    costs_inr: Decimal
    net_inr: Decimal
    cumulative_inr: Decimal


class WhatIfResult(BaseModel):
    current_monthly_bill_inr: Decimal
    new_monthly_bill_inr: Decimal
    minimum_monthly_bill_inr: Decimal
    current_export_income_month_inr: Decimal
    new_export_income_month_inr: Decimal
    monthly_savings_inr: Decimal
    yearly_savings_inr: Decimal
    panel_savings_year1_inr: Decimal
    battery_savings_year1_inr: Decimal
    added_generation_kwh_year: Decimal
    marginal_self_use_percent: Decimal | None
    panel_cost_inr: Decimal
    subsidy_inr: Decimal
    battery_cost_inr: Decimal
    inverter_upgrade_inr: Decimal
    net_cost_inr: Decimal
    panel_payback_years: Decimal | None
    battery_payback_years: Decimal | None
    payback_years: Decimal | None
    npv_inr: Decimal
    irr_percent: Decimal | None
    cash_flow: list[CashFlowYear]
    assumptions: list[str]
    warnings: list[str]
    tariff_verified: bool


# --------------------------------------------------------------------------- the typical day


def solar_shape() -> list[float]:
    """Share of a day's generation in each hour: a sine bell from sunrise to sunset, sums to 1."""
    raw = []
    for h in range(HOURS):
        mid = h + 0.5
        x = (mid - SUNRISE_HOUR) / (SUNSET_HOUR - SUNRISE_HOUR)
        raw.append(math.sin(math.pi * x) if 0 < x < 1 else 0.0)
    total = sum(raw)
    return [v / total for v in raw]


def _normalise(shape: list[float]) -> list[float]:
    total = sum(max(0.0, v) for v in shape)
    if total <= 0:
        return _normalise(list(TYPICAL_LOAD_SHAPE))
    return [max(0.0, v) / total for v in shape]


def simulate_day(load: list[float], gen: list[float], battery_kwh: float, rte: float) -> tuple[list[float], list[float]]:
    """Hourly (import, export) for a typical day. The battery charges from surplus and discharges into deficits."""
    soc = 0.0
    imports, exports = [0.0] * HOURS, [0.0] * HOURS
    for _ in range(2):  # the second day starts with the charge the first evening left
        for h in range(HOURS):
            net = gen[h] - load[h]
            imp = exp = 0.0
            if net >= 0:
                charge = min(net, battery_kwh - soc)
                soc += charge
                exp = net - charge
            else:
                deliver = min(-net, soc * rte)
                soc -= deliver / rte if rte > 0 else 0.0
                imp = -net - deliver
            imports[h], exports[h] = imp, exp
    return imports, exports


def _d(value: float) -> Decimal:
    return Decimal(str(round(value, 6)))


def month_usage(table: TariffTable, imports: list[float], exports: list[float], sanctioned_load_kw: Decimal | None) -> MonthlyUsage:
    days = table.cycle_days
    imp = sum(imports) * days
    bands = None
    if table.tod_bands:
        bands = {b.name: ZERO for b in table.tod_bands}
        for h, kwh in enumerate(imports):
            band = table.band_at(h * 60 + 30)
            if band is not None:
                bands[band.name] += _d(kwh * days)
        imp_d = sum(bands.values(), ZERO)
    else:
        imp_d = _d(imp)
    return MonthlyUsage(import_kwh=imp_d, export_kwh=_d(sum(exports) * days), import_by_band=bands, days=days,
                        sanctioned_load_kw=sanctioned_load_kw)


class _Priced(BaseModel):
    bill: BillBreakdown
    monthly_bill: Decimal
    monthly_export_income: Decimal
    monthly_net_cost: Decimal
    export_kwh_day: float
    import_kwh_day: float


def _price(table: TariffTable, profile: HomeEnergyProfile, kwp: Decimal, battery_kwh: Decimal, a: WhatIfAssumptions,
           degradation: float = 1.0) -> _Priced:
    load_day = float(profile.monthly_load_kwh) / 30.0
    shape = _normalise([float(v) for v in profile.load_shape] if profile.load_shape else list(TYPICAL_LOAD_SHAPE))
    load = [load_day * s for s in shape]
    gen_day = float(kwp * profile.yield_kwh_per_kwp_year / DAYS_PER_YEAR) * degradation
    gen = [gen_day * s for s in solar_shape()]
    usable = float(battery_kwh * a.battery_usable_share)
    imports, exports = simulate_day(load, gen, usable, float(a.battery_round_trip_efficiency))
    if table.export.mode == "gross_metering" and kwp > 0:
        # A gross meter sells all generation and bills all consumption, whatever the hourly overlap.
        imports, exports = load, gen
    bill = calculate_bill(month_usage(table, imports, exports, profile.sanctioned_load_kw), table)
    per_month = Decimal(table.cycle_days) / Decimal(30)
    banked_value = bill.banked_units_out_kwh * table.export.surplus_settlement_per_kwh
    return _Priced(
        bill=bill,
        monthly_bill=round_money(bill.total_inr / per_month),
        monthly_export_income=round_money((bill.export_payout_inr + banked_value) / per_month),
        monthly_net_cost=net_cost(bill, table) / per_month,
        export_kwh_day=sum(exports),
        import_kwh_day=sum(imports),
    )


def self_use_kwh_day(profile: HomeEnergyProfile, kwp: Decimal, battery_kwh: Decimal, a: WhatIfAssumptions) -> float:
    load_day = float(profile.monthly_load_kwh) / 30.0
    shape = _normalise([float(v) for v in profile.load_shape] if profile.load_shape else list(TYPICAL_LOAD_SHAPE))
    load = [load_day * s for s in shape]
    gen_day = float(kwp * profile.yield_kwh_per_kwp_year / DAYS_PER_YEAR)
    gen = [gen_day * s for s in solar_shape()]
    _, exports = simulate_day(load, gen, float(battery_kwh * a.battery_usable_share), float(a.battery_round_trip_efficiency))
    return gen_day - sum(exports)


# --------------------------------------------------------------------------- money over time


def pm_surya_ghar_subsidy(kwp: Decimal) -> Decimal:
    left, total = kwp, ZERO
    for width, per_kw in PM_SURYA_GHAR_TIERS:
        take = min(left, width)
        if take <= 0:
            break
        total += take * per_kw
        left -= take
    return min(total, PM_SURYA_GHAR_CAP)


def payback_years(upfront: Decimal, flows: list[Decimal]) -> Decimal | None:
    """Years until cumulative cash flow covers `upfront`, interpolated within the crossing year."""
    if upfront <= 0:
        return None
    cumulative = -upfront
    for year, flow in enumerate(flows, start=1):
        before = cumulative
        cumulative += flow
        if cumulative >= 0 and flow > 0:
            fraction = -before / flow
            return (Decimal(year - 1) + fraction).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    return None


def npv(rate: float, upfront: float, flows: list[float]) -> float:
    return -upfront + sum(f / (1 + rate) ** y for y, f in enumerate(flows, start=1))


def irr(upfront: float, flows: list[float]) -> float | None:
    """Internal rate of return by bisection; None when the flows never pay back."""
    if upfront <= 0 or sum(flows) <= upfront:
        return None
    low, high = -0.99, 1.0
    if npv(high, upfront, flows) > 0:
        return None
    for _ in range(100):
        mid = (low + high) / 2
        if npv(mid, upfront, flows) > 0:
            low = mid
        else:
            high = mid
    return (low + high) / 2


def _r(value: Decimal | float) -> Decimal:
    return round_money(Decimal(str(value)))


def run_what_if(table: TariffTable, profile: HomeEnergyProfile, request: WhatIfInput,
                assumptions: WhatIfAssumptions | None = None) -> WhatIfResult:
    a = assumptions or WhatIfAssumptions()
    kwp0, batt0 = profile.existing_kwp, profile.existing_battery_kwh
    kwp1, batt1 = kwp0 + request.added_kwp, batt0 + request.added_battery_kwh
    warnings: list[str] = []

    base = _price(table, profile, kwp0, batt0, a)
    panels = _price(table, profile, kwp1, batt0, a)
    full = _price(table, profile, kwp1, batt1, a)

    # --- upfront costs
    panel_cost = request.added_kwp * a.panel_cost_per_kwp_inr
    subsidy = ZERO
    if request.apply_subsidy and request.added_kwp > 0:
        if kwp0 > 0:
            warnings.append("The PM Surya Ghar subsidy is only for a first rooftop installation, so it is not applied to an addition.")
        else:
            subsidy = pm_surya_ghar_subsidy(request.added_kwp)
    battery_cost = request.added_battery_kwh * a.battery_cost_per_kwh_inr
    needs_inverter = request.added_battery_kwh > 0 and batt0 == 0 and not profile.has_hybrid_inverter
    inverter_upgrade = a.hybrid_inverter_upgrade_inr if needs_inverter else ZERO

    # --- yearly flows
    esc, deg = float(a.tariff_escalation_per_year), float(a.degradation_per_year)
    panel_flows: list[Decimal] = []
    battery_flows: list[Decimal] = []
    rows: list[CashFlowYear] = []
    cumulative = -(panel_cost - subsidy + battery_cost + inverter_upgrade)
    for year in range(1, a.years + 1):
        d = (1 - deg) ** (year - 1)
        e = Decimal(str((1 + esc) ** (year - 1)))
        if year == 1:
            b, p, f = base, panels, full
        else:
            b = _price(table, profile, kwp0, batt0, a, d)
            p = _price(table, profile, kwp1, batt0, a, d)
            f = _price(table, profile, kwp1, batt1, a, d)
        panel_saving = (b.monthly_net_cost - p.monthly_net_cost) * 12 * e
        battery_saving = (p.monthly_net_cost - f.monthly_net_cost) * 12 * e
        panel_cost_y = panel_cost * a.om_share_of_panel_cost_per_year
        if year == a.inverter_replacement_year:
            panel_cost_y += request.added_kwp * a.inverter_replacement_per_kwp_inr
        battery_cost_y = ZERO
        if year == a.battery_replacement_year and request.added_battery_kwh > 0:
            battery_cost_y = battery_cost * a.battery_replacement_share_of_cost
        panel_flows.append(panel_saving - panel_cost_y)
        battery_flows.append(battery_saving - battery_cost_y)
        savings = panel_saving + battery_saving
        costs = panel_cost_y + battery_cost_y
        cumulative += savings - costs
        rows.append(CashFlowYear(year=year, savings_inr=_r(savings), costs_inr=_r(costs), net_inr=_r(savings - costs),
                                 cumulative_inr=_r(cumulative)))

    upfront = panel_cost - subsidy + battery_cost + inverter_upgrade
    flows = [p + b for p, b in zip(panel_flows, battery_flows)]
    rate = irr(float(upfront), [float(x) for x in flows])

    # --- what the added panels do
    added_gen_day = float(request.added_kwp * profile.yield_kwh_per_kwp_year / DAYS_PER_YEAR)
    marginal = None
    if added_gen_day > 0:
        used = self_use_kwh_day(profile, kwp1, batt0, a) - self_use_kwh_day(profile, kwp0, batt0, a)
        marginal = (Decimal(str(used / added_gen_day)) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP)

    # --- warnings
    if profile.sanctioned_load_kw is not None and kwp1 > profile.sanctioned_load_kw:
        warnings.append(
            f"{_n(kwp1)} kW of panels is more than your {_n(profile.sanctioned_load_kw)} kW sanctioned load. Most DISCOMs cap "
            "rooftop solar at the sanctioned load, so you may need to apply for a load increase first."
        )
    if request.added_battery_kwh > 0 and table.export.mode == "net_metering" and not table.tod_bands:
        warnings.append(
            "Under net metering without time-of-day rates, exported units already come back 1:1, so a battery adds "
            "backup during outages but saves little or nothing on the bill."
        )
    if not table.verified:
        warnings.append("Rates come from your tariff settings or an illustrative preset, not an official tariff order.")

    new_bill = full.monthly_bill
    monthly_savings = base.monthly_net_cost - full.monthly_net_cost
    assumptions_text = _assumptions(table, profile, a, needs_inverter)
    return WhatIfResult(
        current_monthly_bill_inr=base.monthly_bill,
        new_monthly_bill_inr=new_bill,
        minimum_monthly_bill_inr=round_money(full.bill.minimum_charge_inr * Decimal(30) / Decimal(table.cycle_days)),
        current_export_income_month_inr=base.monthly_export_income,
        new_export_income_month_inr=full.monthly_export_income,
        monthly_savings_inr=_r(monthly_savings),
        yearly_savings_inr=_r(monthly_savings * 12),
        panel_savings_year1_inr=_r((base.monthly_net_cost - panels.monthly_net_cost) * 12),
        battery_savings_year1_inr=_r((panels.monthly_net_cost - full.monthly_net_cost) * 12),
        added_generation_kwh_year=_r(Decimal(str(added_gen_day)) * DAYS_PER_YEAR),
        marginal_self_use_percent=marginal,
        panel_cost_inr=_r(panel_cost),
        subsidy_inr=_r(subsidy),
        battery_cost_inr=_r(battery_cost),
        inverter_upgrade_inr=_r(inverter_upgrade),
        net_cost_inr=_r(upfront),
        panel_payback_years=payback_years(panel_cost - subsidy, panel_flows),
        battery_payback_years=payback_years(battery_cost + inverter_upgrade, battery_flows),
        payback_years=payback_years(upfront, flows),
        npv_inr=_r(npv(float(a.discount_rate), float(upfront), [float(x) for x in flows])),
        irr_percent=None if rate is None else Decimal(str(rate * 100)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP),
        cash_flow=rows,
        assumptions=assumptions_text,
        warnings=warnings,
        tariff_verified=table.verified,
    )


def _n(value: Decimal | float) -> str:
    return format(Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP).normalize(), "f")


def _inr(value: Decimal) -> str:
    return f"Rs {int(value):,}"


def _assumptions(table: TariffTable, profile: HomeEnergyProfile, a: WhatIfAssumptions, inverter: bool) -> list[str]:
    settle = {
        "net_metering": f"net metering: exports offset imports 1:1 in the cycle and units left over are valued at Rs {_n(table.export.surplus_settlement_per_kwh)}/kWh (annual settlement)",
        "net_billing": f"net billing: exports are credited at Rs {_n(table.export.credit_per_kwh)}/kWh",
        "gross_metering": f"gross metering: all generation is sold at Rs {_n(table.export.credit_per_kwh)}/kWh and all use is bought",
        "none": "no export: surplus solar earns nothing",
    }[table.export.mode]
    out = [
        f"Home use {_n(profile.monthly_load_kwh)} kWh a month, from {profile.load_source}.",
        f"Solar yield {_n(profile.yield_kwh_per_kwp_year)} kWh per kW per year ({profile.yield_source}), spread over daylight hours.",
        "Self-use of the added panels comes from matching hourly generation with your hourly use, not a fixed share.",
        f"Your tariff with {settle}.",
        f"Panels {_inr(a.panel_cost_per_kwp_inr)} per kW, battery {_inr(a.battery_cost_per_kwh_inr)} per kWh"
        + (f", plus {_inr(a.hybrid_inverter_upgrade_inr)} to upgrade to a hybrid inverter." if inverter else "."),
        f"Battery: {_n(a.battery_usable_share * 100)}% usable, {_n(a.battery_round_trip_efficiency * 100)}% round-trip efficiency, one cycle a day.",
        f"Panels lose {_n(a.degradation_per_year * 100)}% a year; tariffs rise {_n(a.tariff_escalation_per_year * 100)}% a year.",
        f"Upkeep {_n(a.om_share_of_panel_cost_per_year * 100)}% of the panel cost a year; inverter replaced in year "
        f"{a.inverter_replacement_year}, battery replaced in year {a.battery_replacement_year} at "
        f"{_n(a.battery_replacement_share_of_cost * 100)}% of today's price.",
        f"NPV uses an {_n(a.discount_rate * 100)}% discount rate over {a.years} years.",
        "PM Surya Ghar subsidy: Rs 30,000/kW for the first 2 kW and Rs 18,000 for the 3rd kW (max Rs 78,000), first installation and panels only.",
        "An estimate for planning, not a quote.",
    ]
    return out
