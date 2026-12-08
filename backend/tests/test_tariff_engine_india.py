"""
India-specific behaviour of the shared tariff engine: minimum-charge floor, duty base, ToD rupee adjustments,
gross metering payouts, net-metering annual settlement, bimonthly cycles, the home-tariff adapter, DISCOM presets
and the daily solar-savings definition.

Every expected figure is derived BY HAND in the comment next to it. Do not "fix" an expectation by re-running code.
"""
from __future__ import annotations

from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.agents_platform.agents.bill_tariff.calculator import bill_for_period
from app.agents_platform.agents.bill_tariff.home import (
    HomeTariff,
    SlabIn,
    TariffConfigError,
    TodWindowIn,
    detail_to_columns,
    home_tariff_from_row,
    table_from_home,
    tariff_presets,
)
from app.agents_platform.agents.bill_tariff.models import MonthlyUsage, TariffTable
from app.agents_platform.agents.bill_tariff.savings import DayEnergy, daily_solar_savings, split_by_band

D = Decimal

SLABS = [SlabIn(upto_kwh=D(100), rate=D(4)), SlabIn(upto_kwh=D(300), rate=D(6)), SlabIn(rate=D(8))]


def home(**kw) -> HomeTariff:
    base = dict(energy_charge_inr_per_kwh=D("8.5"), export_credit_inr_per_kwh=D(3), meter_type="Net metering")
    base.update(kw)
    return HomeTariff(**base)


def bill(table: TariffTable, imp, exp=0, **kw):
    return bill_for_period(MonthlyUsage(import_kwh=D(imp), export_kwh=D(exp), **kw), table)


# --------------------------------------------------------------------------- slabs and cycles


@pytest.mark.parametrize("units, expected", [
    (100, 400),        # exactly at the first limit: all at Rs 4
    (101, 406),        # one unit into slab 2
    (300, 1600),       # 400 + 200 x 6
    (301, 1608),       # + 1 x 8
])
def test_telescopic_slab_boundaries(units, expected):
    t = table_from_home(home(slabs=SLABS, meter_type="No export"))
    assert bill(t, units).total_inr == D(expected)


def test_bimonthly_cycle_doubles_slab_widths_and_fixed_charge():
    # 60-day bill: slab limits 200 / 600, fixed 2 x 100. 250 units = 200 x 4 + 50 x 6 = 1100, + 200 fixed = 1300.
    t = table_from_home(home(slabs=SLABS, meter_type="No export", fixed_charge_inr=D(100), fixed_charge_basis="per_month",
                             billing_cycle="bimonthly"))
    assert t.cycle_days == 60
    assert bill(t, 250, days=60).total_inr == D(1300)


def test_fixed_charge_per_kw_of_sanctioned_load():
    # Rs 50/kW/month x 3 kW = 150, + 100 units x 8.5 = 850 -> 1000
    t = table_from_home(home(meter_type="No export", fixed_charge_inr=D(50), fixed_charge_basis="per_kw_month"))
    assert bill(t, 100, sanctioned_load_kw=D(3)).total_inr == D(1000)


# --------------------------------------------------------------------------- duty, FAC, floor


def test_duty_on_energy_fixed_and_fac():
    # energy 100 x 8.5 = 850; fixed 100; FAC 100 x 0.5 = 50; duty 16% of 1000 = 160 -> 1160
    t = table_from_home(home(meter_type="No export", fixed_charge_inr=D(100), fac_inr_per_kwh=D("0.5"),
                             electricity_duty_pct=D(16), duty_on="energy_fixed_fac"))
    b = bill(t, 100)
    assert (b.duty_inr, b.total_inr) == (D(160), D(1160))
    # Duty on energy only: 16% of 850 = 136 -> 1136
    t2 = table_from_home(home(meter_type="No export", fixed_charge_inr=D(100), fac_inr_per_kwh=D("0.5"),
                              electricity_duty_pct=D(16)))
    assert bill(t2, 100).total_inr == D(1136)


def test_net_metering_offsets_one_for_one_and_never_goes_below_fixed_plus_duty():
    # import 200, export 250: billed 0, 50 banked. Bill = fixed 100 + 16% duty on it = 116 (the minimum charge).
    t = table_from_home(home(fixed_charge_inr=D(100), electricity_duty_pct=D(16), duty_on="energy_fixed_fac"))
    b = bill(t, 200, 250)
    assert b.billed_units_kwh == 0 and b.banked_units_out_kwh == D(50)
    assert b.total_inr == b.minimum_charge_inr == D(116)


def test_net_metering_partial_offset():
    # import 300, export 120 -> 180 billed x 8.5 = 1530
    assert bill(table_from_home(home()), 300, 120).total_inr == D(1530)


def test_net_metering_annual_surplus_is_paid_at_the_settlement_rate():
    # 40 banked in + 30 export - 20 import = 50 surplus at year end x Rs 2.9 = 145 paid out, bank emptied.
    t = table_from_home(home(surplus_settlement_inr_per_kwh=D("2.9")))
    b = bill(t, 20, 30, banked_units_in=D(40), settle_surplus=True)
    assert (b.surplus_settled_kwh, b.export_payout_inr, b.banked_units_out_kwh) == (D(50), D(145), D(0))
    assert b.total_inr == D(0)  # no fixed charge on this table


def test_net_billing_credit_stops_at_the_floor():
    # import 100 x 8.5 = 850 + fixed 100 = 950; export 400 x 3 = 1200 credit, but only 850 may apply -> 100.
    t = table_from_home(home(settlement_mode="net_billing", fixed_charge_inr=D(100)))
    b = bill(t, 100, 400)
    assert (b.export_credit_inr, b.total_inr, b.credit_lapsed_inr) == (D(850), D(100), D(350))


def test_gross_metering_pays_generation_separately_from_the_bill():
    # Consumption 300 x 8.5 = 2550 billed in full; generation 400 x Rs 3 = 1200 paid out, not netted.
    t = table_from_home(home(meter_type="Gross metering"))
    b = bill(t, 300, 400)
    assert (b.total_inr, b.export_credit_inr, b.export_payout_inr) == (D(2550), D(0), D(1200))


def test_no_export_pays_nothing():
    b = bill(table_from_home(home(meter_type="No export")), 100, 500)
    assert (b.total_inr, b.export_payout_inr) == (D(850), D(0))


# --------------------------------------------------------------------------- ToD


def tod_home(**kw):
    return home(meter_type="No export", tod_windows=[
        TodWindowIn(label="Solar hours", start="09:00", end="17:00", adjust_inr_per_kwh=D("-1")),
        TodWindowIn(label="Peak", start="18:00", end="22:00", adjust_inr_per_kwh=D("1.5")),
    ], **kw)


def test_tod_windows_fill_the_rest_of_the_day_with_a_normal_band():
    t = table_from_home(tod_home())
    spans = sorted((b.start, b.end, b.adjust_inr_per_kwh) for b in t.tod_bands)
    assert spans == [("09:00", "17:00", D(-1)), ("17:00", "18:00", 0), ("18:00", "22:00", D("1.5")), ("22:00", "09:00", 0)]


def test_tod_rupee_adjustment_is_a_rebate_in_solar_hours_and_a_surcharge_at_peak():
    t = table_from_home(tod_home())
    names = {b.start: b.name for b in t.tod_bands}
    split = {names["09:00"]: D(100), names["18:00"]: D(100), names["17:00"]: D(0), names["22:00"]: D(0)}
    # 200 x 8.5 = 1700; ToD: 100 x -1 + 100 x 1.5 = +50 -> 1750
    b = bill(t, 200, import_by_band=split)
    assert (b.tod_adjustment_inr, b.total_inr) == (D(50), D(1750))


def test_overlapping_tod_windows_are_rejected():
    with pytest.raises(TariffConfigError, match="overlaps"):
        table_from_home(home(tod_windows=[
            TodWindowIn(label="A", start="09:00", end="17:00", adjust_inr_per_kwh=D(-1)),
            TodWindowIn(label="B", start="16:00", end="20:00", adjust_inr_per_kwh=D(1)),
        ]))


def test_wrapping_window_overlap_is_caught():
    with pytest.raises(TariffConfigError, match="overlaps"):
        table_from_home(home(tod_windows=[
            TodWindowIn(label="Night", start="22:00", end="06:00", adjust_inr_per_kwh=D(-1)),
            TodWindowIn(label="Early", start="05:00", end="07:00", adjust_inr_per_kwh=D(1)),
        ]))


def test_bad_slabs_and_rates_are_rejected_with_readable_messages():
    with pytest.raises(TariffConfigError, match="last slab"):
        table_from_home(home(slabs=[SlabIn(upto_kwh=D(100), rate=D(4))]))
    with pytest.raises(TariffConfigError, match="higher than the one before"):
        table_from_home(home(slabs=[SlabIn(upto_kwh=D(200), rate=D(4)), SlabIn(upto_kwh=D(100), rate=D(6)), SlabIn(rate=D(8))]))
    with pytest.raises(ValidationError):
        SlabIn(upto_kwh=D(100), rate=D(26))


# --------------------------------------------------------------------------- rows, presets


class Row:
    def __init__(self, **kw):
        self.__dict__.update(dict(energy_charge_inr_per_kwh=D("8.5"), export_credit_inr_per_kwh=D(3),
                                  sanctioned_load_kw=D(5), meter_type="Net metering", discom=None), **kw)


def test_detail_round_trips_through_grid_columns():
    h = tod_home(slabs=SLABS, fixed_charge_inr=D(120), electricity_duty_pct=D(16))
    row = Row(**{**detail_to_columns(h), "meter_type": "No export"})
    back = home_tariff_from_row(row)
    assert back.slabs == h.slabs and back.tod_windows == h.tod_windows and back.fixed_charge_inr == D(120)


def test_a_corrupt_stored_detail_falls_back_to_the_flat_rate():
    row = Row(slabs=[{"upto_kwh": 100, "rate": 4}], tod_windows=None)  # last slab not open-ended
    back = home_tariff_from_row(row)
    assert back.slabs is None and table_from_home(back).slabs[0].rate == D("8.5")


def test_meter_type_maps_to_settlement_mode():
    assert home(meter_type="Gross metering").effective_settlement == "gross_metering"
    assert home(meter_type="No export").effective_settlement == "no_export"
    assert home(meter_type="Net metering", settlement_mode="net_billing").effective_settlement == "net_billing"


def test_presets_are_illustrative_and_price_cleanly():
    presets = {p.id: p for p in tariff_presets()}
    assert {"msedcl-residential", "bescom-residential", "tpddl-residential", "generic-residential"} <= set(presets)
    assert list(presets)[-1] == "generic-residential"
    for p in presets.values():
        assert p.verified is False and "illustrative" in p.source.lower()
        t = table_from_home(HomeTariff(energy_charge_inr_per_kwh=p.energy_charge_inr_per_kwh,
                                       export_credit_inr_per_kwh=p.export_credit_inr_per_kwh, **p.detail.model_dump()))
        assert bill(t, 250, sanctioned_load_kw=D(3)).total_inr > 0
    msedcl = presets["msedcl-residential"].detail
    assert msedcl.tod_windows and msedcl.tod_windows[0].adjust_inr_per_kwh < 0  # solar hours are discounted
    assert presets["bescom-residential"].detail.settlement_mode == "gross_metering"


# --------------------------------------------------------------------------- daily solar savings


def day(solar, load, imp, exp) -> DayEnergy:
    return DayEnergy.of(solar=solar, load=load, imported=imp, exported=exp)


def test_savings_is_bill_without_minus_bill_with_on_a_flat_tariff():
    # Net billing, Rs 8.5 / Rs 3. Without: 10 x 8.5 = 85. With: 4 x 8.5 - 6 x 3 = 16. Saving 69.
    t = table_from_home(home(settlement_mode="net_billing", fixed_charge_inr=D(100)))
    s = daily_solar_savings(day(12, 10, 4, 6), t)
    assert s.amount_inr == D(69)


def test_net_metering_values_daily_surplus_at_the_settlement_rate_not_retail():
    # Load 10, import 2, export 8 -> 6 kWh/day banked. Without 85. With: billed 0, 6 x 3 = 18 credit. Saving 103.
    s = daily_solar_savings(day(16, 10, 2, 8), table_from_home(home()))
    assert s.amount_inr == D(103)


def test_battery_losses_reduce_savings_through_the_meter():
    # Same sun, but 1 kWh lost in the battery shows up as 1 kWh more import: saving falls by exactly 8.5.
    t = table_from_home(home(meter_type="No export"))
    no_batt = daily_solar_savings(day(8, 10, 2, 0), t)
    lossy = daily_solar_savings(day(8, 10, 3, 0), t)
    assert no_batt.amount_inr - lossy.amount_inr == D("8.5")


def test_gross_metering_saving_is_the_feed_in_value_of_generation():
    # All load bought either way; 12 kWh x Rs 3 sold = 36.
    s = daily_solar_savings(day(12, 10, 4, 6), table_from_home(home(meter_type="Gross metering")))
    assert s.amount_inr == D(36)


def test_slabbed_savings_are_priced_at_the_marginal_slab_of_the_month_so_far():
    # No export. Month so far 250 kWh imported (no solar before). Today load 10, import 4 (6 kWh solar).
    # Without: 250 -> 260 crosses into the Rs 8 slab at 300? no: 250..260 stays in slab 2 (Rs 6) -> 60.
    # With: 250 -> 254 at Rs 6 -> 24. Saving 36 = 6 kWh x Rs 6.
    t = table_from_home(home(slabs=SLABS, meter_type="No export"))
    mtd = day(0, 250, 250, 0)
    s = daily_solar_savings(day(6, 10, 4, 0), t, month_to_date=mtd)
    assert s.marginal and s.amount_inr == D(36)
    # Further up the month (300 kWh so far) the same day saves 6 x Rs 8 = 48.
    assert daily_solar_savings(day(6, 10, 4, 0), t, month_to_date=day(0, 300, 300, 0)).amount_inr == D(48)


def test_prorated_savings_use_the_slab_a_typical_month_reaches():
    # Day x 30: load 300, import 120. Without: 400 + 200 x 6 = 1600. With: 400 + 20 x 6 = 520. (1080) / 30 = 36.
    t = table_from_home(home(slabs=SLABS, meter_type="No export"))
    assert daily_solar_savings(day(6, 10, 4, 0), t).amount_inr == D(36)


def test_tod_places_self_used_solar_in_the_midday_band():
    t = table_from_home(tod_home())
    split = split_by_band(t, D(24), D(6))
    solar_band = t.band_at(12 * 60 + 30).name
    # 24 kWh spread by hours: 8 h solar window -> 8 kWh, plus the 6 kWh midday solar.
    assert split[solar_band] == D(14)
    assert sum(split.values()) == D(30)
    # Solar displaces kWh that would have had the Rs 1 rebate: saving 6 x (8.5 - 1) = 45.
    assert daily_solar_savings(day(6, 10, 4, 0), t).amount_inr == D(45)


def test_the_homes_own_rate_beats_an_illustrative_preset_in_tariff_selection():
    from datetime import date

    from app.agents_platform.agents.bill_tariff.tables import table_for

    own = table_for("MSEDCL", "residential", date(2026, 6, 1), flat_rate=7.5)
    assert own.is_fallback and own.table.slabs[0].rate == D("7.5") and "tariff settings" in own.reason
    preset = table_for("MSEDCL", "residential", date(2026, 6, 1))
    assert preset.table.id == "msedcl-residential"
