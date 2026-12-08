"""Upgrade what-if: subsidy, payback/NPV/IRR maths, battery value by tariff, floors, warnings, self-use."""
from __future__ import annotations

from decimal import Decimal

import pytest

from app.agents_platform.agents.bill_tariff.home import HomeTariff, TodWindowIn, table_from_home
from app.agents_platform.agents.bill_tariff.investment import (
    HomeEnergyProfile,
    WhatIfInput,
    irr,
    npv,
    payback_years,
    pm_surya_ghar_subsidy,
    run_what_if,
    simulate_day,
    solar_shape,
    yield_for_location,
)

D = Decimal


def tariff(**kw):
    base = dict(energy_charge_inr_per_kwh=D("8.5"), export_credit_inr_per_kwh=D(3), meter_type="Net metering",
                fixed_charge_inr=D(100))
    base.update(kw)
    return table_from_home(HomeTariff(**base))


def profile(kwp=3, load=450, battery=0, sanctioned=5) -> HomeEnergyProfile:
    return HomeEnergyProfile(existing_kwp=D(kwp), existing_battery_kwh=D(battery), monthly_load_kwh=D(load),
                             load_source="test", yield_kwh_per_kwp_year=D(1450), yield_source="Pune",
                             sanctioned_load_kw=D(sanctioned))


@pytest.mark.parametrize("kwp, expected", [(1, 30000), (2, 60000), (3, 78000), (5, 78000), (D("2.5"), 69000)])
def test_pm_surya_ghar_subsidy_tiers_and_cap(kwp, expected):
    assert pm_surya_ghar_subsidy(D(kwp)) == D(expected)


def test_payback_interpolates_within_the_crossing_year():
    assert payback_years(D(100), [D(40), D(40), D(40)]) == D("2.5")
    assert payback_years(D(100), [D(10)] * 5) is None
    assert payback_years(D(0), [D(10)]) is None


def test_npv_and_irr_agree():
    flows = [30.0] * 10
    rate = irr(100.0, flows)
    assert rate is not None and abs(npv(rate, 100.0, flows)) < 1e-6
    assert 0.27 < rate < 0.28  # 10 x 30 on 100 is about a 27.3% IRR
    assert irr(100.0, [5.0] * 10) is None


def test_location_yield():
    assert yield_for_location("Kothrud, Pune") == (1450, "Pune")
    assert yield_for_location("Jaipur")[0] == 1550
    assert yield_for_location(None) == (1400, None)


def test_solar_shape_sums_to_one_and_is_zero_at_night():
    shape = solar_shape()
    assert abs(sum(shape) - 1) < 1e-9 and shape[0] == 0 and shape[23] == 0 and max(shape) == shape[12]


def test_battery_simulation_conserves_energy_with_losses():
    load = [1.0] * 24
    gen = [0.0] * 6 + [3.0] * 8 + [0.0] * 10  # 24 kWh made, 24 used
    imports, exports = simulate_day(load, gen, battery_kwh=5.0, rte=0.9)
    # Surplus 16 kWh; 5 stored, 11 exported; 5 x 0.9 = 4.5 delivered at night -> 16 - 4.5 = 11.5 imported.
    assert abs(sum(exports) - 11.0) < 1e-9 and abs(sum(imports) - 11.5) < 1e-9


def test_adding_panels_lowers_the_bill_and_floors_at_the_minimum_charge():
    r = run_what_if(tariff(), profile(kwp=1, load=450), WhatIfInput(added_kwp=D(4)))
    assert r.new_monthly_bill_inr < r.current_monthly_bill_inr
    assert r.new_monthly_bill_inr >= r.minimum_monthly_bill_inr == D(100)
    assert r.panel_payback_years is not None and r.yearly_savings_inr > 0
    assert len(r.cash_flow) == 25 and r.cash_flow[11].costs_inr > r.cash_flow[10].costs_inr  # inverter, year 12


def test_new_bill_is_never_zero_on_defaults():
    r = run_what_if(tariff(), profile(), WhatIfInput(added_kwp=D(2), added_battery_kwh=D(5)))
    assert r.new_monthly_bill_inr >= D(100)


def test_marginal_self_use_falls_as_the_system_grows():
    small = run_what_if(tariff(), profile(kwp=0, load=450), WhatIfInput(added_kwp=D(1)))
    big = run_what_if(tariff(), profile(kwp=6, load=450), WhatIfInput(added_kwp=D(1)))
    assert small.marginal_self_use_percent > big.marginal_self_use_percent
    assert 0 <= big.marginal_self_use_percent <= 100


def test_battery_saves_nothing_under_pure_net_metering_without_tod():
    r = run_what_if(tariff(), profile(kwp=5), WhatIfInput(added_battery_kwh=D(5)))
    assert r.battery_savings_year1_inr <= 0  # only round-trip losses
    assert r.battery_payback_years is None
    assert any("net metering without time-of-day" in w for w in r.warnings)


def test_battery_earns_when_exports_are_worth_less_than_imports():
    # Net billing at Rs 3 vs Rs 8.5 import: each shifted kWh is worth about 8.5 x 0.9 - 3.
    r = run_what_if(tariff(settlement_mode="net_billing"), profile(kwp=5), WhatIfInput(added_battery_kwh=D(5)))
    assert r.battery_savings_year1_inr > 0
    # 365 cycles of up to 4.5 kWh -> at most 1642 kWh x (8.5 x 0.9 - 3) a year.
    assert r.battery_savings_year1_inr < D(1643) * (D("8.5") * D("0.9") - 3)


def test_a_peak_surcharge_makes_the_battery_worth_more():
    # Net billing: the battery moves solar from export into the evening peak, so a peak surcharge adds to its value.
    peak = [TodWindowIn(label="Peak", start="18:00", end="22:00", adjust_inr_per_kwh=D(2))]
    flat = run_what_if(tariff(settlement_mode="net_billing"), profile(kwp=4), WhatIfInput(added_battery_kwh=D(5)))
    tod = run_what_if(tariff(settlement_mode="net_billing", tod_windows=peak), profile(kwp=4), WhatIfInput(added_battery_kwh=D(5)))
    assert tod.battery_savings_year1_inr > flat.battery_savings_year1_inr > 0


def test_on_grid_home_pays_for_a_hybrid_inverter_once():
    r = run_what_if(tariff(), profile(), WhatIfInput(added_battery_kwh=D(5)))
    assert r.inverter_upgrade_inr == D(60000) and r.battery_cost_inr == D(125000)
    hybrid = profile().model_copy(update={"has_hybrid_inverter": True})
    assert run_what_if(tariff(), hybrid, WhatIfInput(added_battery_kwh=D(5))).inverter_upgrade_inr == 0


def test_subsidy_only_for_a_first_install_and_panels_only():
    first = run_what_if(tariff(), profile(kwp=0), WhatIfInput(added_kwp=D(3), added_battery_kwh=D(5), apply_subsidy=True))
    assert first.subsidy_inr == D(78000)
    assert first.net_cost_inr == D(3 * 52000 - 78000 + 5 * 25000 + 60000)
    addition = run_what_if(tariff(), profile(kwp=3), WhatIfInput(added_kwp=D(2), apply_subsidy=True))
    assert addition.subsidy_inr == 0 and any("first rooftop" in w for w in addition.warnings)


def test_warns_when_panels_exceed_sanctioned_load():
    r = run_what_if(tariff(), profile(kwp=4, sanctioned=5), WhatIfInput(added_kwp=D(2)))
    assert any("sanctioned load" in w for w in r.warnings)
    assert not any("sanctioned load" in w for w in run_what_if(tariff(), profile(kwp=3), WhatIfInput(added_kwp=D(2))).warnings)


def test_export_income_is_reported_separately_from_the_bill():
    r = run_what_if(tariff(meter_type="Gross metering"), profile(kwp=0), WhatIfInput(added_kwp=D(3)))
    # Gross metering: the bill still buys all use; the sale shows up as export income only.
    assert r.new_monthly_bill_inr == r.current_monthly_bill_inr
    assert r.new_export_income_month_inr > 0 and r.yearly_savings_inr > 0


def test_assumptions_are_listed():
    r = run_what_if(tariff(), profile(), WhatIfInput(added_kwp=D(1)))
    text = " ".join(r.assumptions)
    for needle in ("1450", "52,000", "25,000", "0.5%", "3%", "year 12", "year 10", "PM Surya Ghar", "not a quote"):
        assert needle in text, needle
