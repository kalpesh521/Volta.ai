"""
Every rupee from the one tariff engine: weekly/monthly reports, Suryaa's bill agent and the use-the-surplus tip all price
on the home's own tariff table (slabs, fixed charge, duty, FAC, ToD, export settlement), as Overview already does.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.agents_platform.agents.bill_tariff import MonthlyUsage, calculate_bill
from app.agents_platform.agents.bill_tariff.agent import BillTariffAgent
from app.agents_platform.agents.bill_tariff.home import (
    HOME_SETTINGS_REASON,
    HomeTariff,
    SlabIn,
    TodWindowIn,
    select_home_table,
    table_from_home,
)
from app.agents_platform.agents.bill_tariff.savings import DayEnergy, self_use_value
from app.agents_platform.agents.bill_tariff.tables import FLAT_TABLE_ID
from app.agents_platform.ambient import home_tariff as home_tariff_module
from app.agents_platform.ambient.common import HouseholdTarget
from app.agents_platform.ambient.history import Totals
from app.agents_platform.ambient.recommender.engine import build_candidates, surplus_value_inr
from app.agents_platform.ambient.recommender.models import ExportSettlement, HistorySummary, HomeTraits, Kind
from app.agents_platform.ambient.recommender.signals import home_traits
from app.agents_platform.ambient.reporter.bill import GROSS_NOTE, TOD_SPREAD_NOTE, estimate_bill
from app.agents_platform.ambient.reporter.periods import PeriodKind, last_complete_period
from app.agents_platform.budgets.tiers import Tier
from app.modules.assistant.domain.grounding import check_grounding
from tests.test_bill_tariff_agent import FakeData, call
from tests.test_recommender_engine import inputs
from tests.test_reporter_engine import report, week_days
from tests.test_reporter_service_api import gateway, make_user, reports, runner_for, stored_body, target

WEEK = last_complete_period(PeriodKind.WEEKLY, date(2026, 11, 16))
OCTOBER = last_complete_period(PeriodKind.MONTHLY, date(2026, 11, 1))
NOW = datetime(2026, 11, 14, 10, 0, tzinfo=timezone.utc)


def home(settlement="net_metering", **kw) -> HomeTariff:
    """A detailed home tariff: three telescopic slabs, a per-kW fixed charge, duty and FAC."""
    base = dict(
        energy_charge_inr_per_kwh=Decimal("7"), export_credit_inr_per_kwh=Decimal("2.5"), sanctioned_load_kw=Decimal("3"),
        slabs=[SlabIn(upto_kwh=Decimal("100"), rate=Decimal("4")), SlabIn(upto_kwh=Decimal("300"), rate=Decimal("7")),
               SlabIn(rate=Decimal("10"))],
        fixed_charge_inr=Decimal("100"), fixed_charge_basis="per_kw_month", electricity_duty_pct=Decimal("16"),
        fac_inr_per_kwh=Decimal("0.5"), settlement_mode=settlement,
    )
    return HomeTariff(**{**base, **kw})


TOD = [TodWindowIn(label="Solar", start="10:00", end="14:00", adjust_inr_per_kwh=Decimal("-1")),
       TodWindowIn(label="Peak", start="18:00", end="22:00", adjust_inr_per_kwh=Decimal("2"))]


def totals(days=7, *, imp=10.0, exp=4.0, solar=12.0, load=18.0) -> Totals:
    return Totals(days_with_data=days, solar_kwh=solar * days, consumption_kwh=load * days, import_kwh=imp * days, export_kwh=exp * days)


def bill_for(t: Totals, h: HomeTariff | None, period=WEEK, **kw):
    args = dict(discom=None, flat_rate=7.0, export_credit=2.5, sanctioned_load_kw=None, meter_type="Net metering")
    args.update(kw)
    return estimate_bill(totals=t, period=period, home=h, **args)


# ============================================================================ 1. reports


def test_the_report_bill_is_the_engine_bill_on_the_homes_own_table():
    h = home()
    out = bill_for(totals(), h)
    expected = calculate_bill(
        MonthlyUsage(import_kwh=Decimal("70"), export_kwh=Decimal("28"), days=7, sanctioned_load_kw=Decimal("3")),
        table_from_home(h),
    )
    assert out.total_inr == float(expected.total_inr)
    assert (out.tariff_id, out.own_tariff, out.tariff_is_fallback, out.settlement) == ("home-tariff", True, False, "net_metering")
    assert out.fixed_charge_inr == pytest.approx(70.0), "100 INR per kW x 3 kW, prorated to 7 days"
    assert out.duty_inr > 0 and out.fuel_adjustment_inr > 0
    flat = bill_for(totals(), None)
    assert flat.tariff_id == FLAT_TABLE_ID and flat.tariff_is_fallback and not flat.own_tariff
    assert out.total_inr != flat.total_inr, "slabs, fixed charge and duty are not a flat rupee rate"


def test_the_report_bill_settles_exports_the_way_the_homes_meter_does():
    t = totals(imp=10.0, exp=4.0)
    net = bill_for(t, home("net_metering"))
    billing = bill_for(t, home("net_billing"))
    none = bill_for(t, home("no_export"))
    gross = bill_for(t, home("gross_metering"))

    # Net metering: 28 exported units offset 28 of the 70 imported one for one, only 42 are billed.
    only_net = calculate_bill(MonthlyUsage(import_kwh=Decimal("42"), days=7, sanctioned_load_kw=Decimal("3")),
                              table_from_home(home("no_export")))
    assert net.export_credit_inr == 0.0 and net.energy_charge_inr == float(only_net.energy_charge_inr)
    # Net billing: all 70 imported units are billed and the 28 exported are credited at 2.5.
    assert billing.export_credit_inr == pytest.approx(70.0) and billing.energy_charge_inr > net.energy_charge_inr
    assert none.export_credit_inr == 0.0 and none.total_inr > billing.total_inr, "no export earns nothing"
    # Gross metering bills all 126 kWh used and pays the 84 kWh generated outside the bill.
    assert gross.export_payout_inr == pytest.approx(84 * 2.5) and gross.total_inr > none.total_inr and GROSS_NOTE in gross.notes
    assert len({net.total_inr, billing.total_inr, none.total_inr, gross.total_inr}) == 4


def test_net_metering_banks_the_surplus_and_values_nothing_at_retail():
    out = bill_for(totals(31, imp=2.0, exp=5.0), home(), period=OCTOBER)
    assert out.banked_units_out_kwh == 93.0 and out.export_credit_inr == 0.0
    assert out.total_inr == pytest.approx(out.fixed_charge_inr), "no energy billed; only the fixed charge (duty is on energy)"


def test_time_of_day_rates_are_applied_and_the_spread_assumption_is_stated():
    out = bill_for(totals(), home(tod_windows=TOD))
    assert out.tod_adjustment_inr != 0.0 and TOD_SPREAD_NOTE in out.notes
    body = report(WEEK, week_days(WEEK), bill_out=out)
    assert TOD_SPREAD_NOTE in body.warnings and body.unverified, "the assumption and the estimate flag reach the reader"
    assert TOD_SPREAD_NOTE not in bill_for(totals(), home()).notes


def test_the_fallback_is_flagged_and_the_flat_fallback_still_follows_the_meter():
    net = bill_for(totals(), None, meter_type="Net metering")
    nothing = bill_for(totals(), None, meter_type="No export")
    assert net.settlement == "net_metering" and nothing.settlement == "none"
    assert net.total_inr < nothing.total_inr
    body = report(WEEK, week_days(WEEK), bill_out=net)
    assert any("fallback tariff" in w for w in body.warnings)


def test_select_home_table_prefers_the_homes_settings_over_the_discom_preset():
    sel = select_home_table(home(), discom="MSEDCL", category="residential", on_date=date(2026, 11, 1), flat_rate=7.0)
    assert sel.table.id == "home-tariff" and not sel.is_fallback and sel.reason == HOME_SETTINGS_REASON


async def test_the_report_runner_prices_on_the_loaded_home_tariff(db_session):
    user = await make_user(db_session)
    gw = await gateway()
    runner = runner_for(gw)
    seen = []

    async def loader(db, t):
        seen.append(t.household_id)
        return home(tod_windows=TOD)

    runner._tariff_loader = loader
    await runner.run(db_session, target(user), WEEK)
    (row,) = await reports(db_session)
    body = stored_body(row)
    assert seen == [target(user).household_id]
    assert body.bill.own_tariff and body.bill.tariff_id == "home-tariff" and not body.bill.tariff_is_fallback
    assert TOD_SPREAD_NOTE in body.warnings and "estimate" in body.narrative.lower()


async def test_the_default_loader_reads_the_homes_grid_row_with_overviews_gate(monkeypatch):
    grid = SimpleNamespace(
        tariff_type="Slab-based", energy_charge_inr_per_kwh=Decimal("7"), export_credit_inr_per_kwh=Decimal("2.5"),
        meter_type="Net metering", sanctioned_load_kw=Decimal("3"), discom="MSEDCL",
        slabs=[{"upto_kwh": 100, "rate": 4}, {"upto_kwh": None, "rate": 9}], fixed_charge_inr=Decimal("50"),
        fixed_charge_basis="per_month", electricity_duty_pct=None, duty_on=None, fac_inr_per_kwh=None, tod_windows=None,
        settlement_mode=None, surplus_settlement_inr_per_kwh=None, billing_cycle=None, tariff_preset=None,
    )
    owner = HouseholdTarget(user_id="u1", household_id="h1", tier=Tier.PLUS)  # type: ignore[arg-type]
    systems = {"h1": SimpleNamespace(user_id="u1", system_type="hybrid", grid_config=grid)}

    class Repo:
        def __init__(self, db):
            pass

        async def get_system_by_household(self, household_id):
            return systems.get(household_id)

    monkeypatch.setattr(home_tariff_module, "OnboardingRepository", Repo)
    loaded = await home_tariff_module.load_home_tariff(None, owner)
    assert loaded is not None and len(loaded.slabs) == 2 and loaded.fixed_charge_inr == Decimal("50")
    assert await home_tariff_module.load_home_tariff(None, replace(owner, user_id="someone else")) is None
    systems["h1"].system_type = "Off-grid"
    assert await home_tariff_module.load_home_tariff(None, owner) is None


# ============================================================================ 2. Suryaa's bill agent


def bill_agent(h: HomeTariff | None, **kw) -> BillTariffAgent:
    return BillTariffAgent(FakeData(**kw), now=lambda: NOW, home_tariff=(lambda: h))


async def test_the_bill_agent_prices_on_the_homes_own_table_and_stays_grounded():
    result = await bill_agent(home(), bill=2000.0).run(call("What will my bill be?"))
    facts = result.facts["bill_tariff"]
    assert facts["tariff"]["tariff_id"] == "home-tariff" and facts["tariff"]["tariff_is_fallback"] is False
    assert facts["tariff"]["tariff_export_settlement"] == "net_metering"
    assert facts["bill"]["sanctioned_load_charge_inr"] == 300.0 and facts["bill"]["duty_inr"] > 0
    assert abs(facts["bill"]["total_inr"] - 2000.0) <= 1.0, "units are inverted on the home's slabs"
    assert not any("Sanctioned-load charge not applied" in w for w in result.warnings), "the per-kW fixed charge is priced"
    grounding = check_grounding(result.draft.model_dump(), facts=[result.facts])
    assert grounding.ok, grounding.ungrounded


async def test_the_bill_agent_units_differ_from_a_flat_rate_estimate():
    own = (await bill_agent(home(), bill=2000.0).run(call("my bill?"))).facts["bill_tariff"]
    flat = (await bill_agent(None, bill=2000.0).run(call("my bill?"))).facts["bill_tariff"]
    assert own["usage_basis"]["estimated_import_kwh"] != flat["usage_basis"]["estimated_import_kwh"]


@pytest.mark.parametrize(
    "overrides, mode",
    [({"meter_type": "Net metering"}, "net_metering"), ({"meter_type": "Gross metering"}, "gross_metering"),
     ({"meter_type": "Net metering", "zero_export_mode": True}, "none"), ({}, "net_billing")],
)
async def test_without_home_settings_the_flat_fallback_follows_the_meter(overrides, mode):
    result = await bill_agent(None, **overrides).run(call("my bill?"))
    tariff = result.facts["bill_tariff"]["tariff"]
    assert tariff["tariff_is_fallback"] is True and tariff["tariff_export_settlement"] == mode


async def test_a_what_if_on_the_homes_table_is_grounded():
    result = await bill_agent(home(tod_windows=TOD), bill=2500.0).run(call("What if I add 2 kWp of solar?"))
    assert result.facts["bill_tariff"].get("what_if"), "the scenario ran on the home's table"
    grounding = check_grounding(result.draft.model_dump(), facts=[result.facts])
    assert grounding.ok, grounding.ungrounded


# ============================================================================ 3. use the surplus


DAY = DayEnergy.of(solar=12.0, load=18.0, imported=10.0, exported=4.0)


@pytest.mark.parametrize("tod", [None, TOD])
def test_using_surplus_is_worth_nothing_under_net_metering(tod):
    assert self_use_value(DAY, Decimal("3"), table_from_home(home("net_metering", tod_windows=tod))) == 0


def test_using_surplus_is_worth_retail_minus_credit_under_net_billing_and_retail_without_export():
    flat = dict(slabs=None, fixed_charge_inr=None, electricity_duty_pct=None, fac_inr_per_kwh=None)
    billing = self_use_value(DAY, Decimal("3"), table_from_home(home("net_billing", **flat)))
    none = self_use_value(DAY, Decimal("3"), table_from_home(home("no_export", **flat)))
    assert billing == Decimal("13.50"), "3 kWh x (7 retail - 2.5 credit)"
    assert none == Decimal("21.00"), "3 kWh x 7 retail: the surplus would have been curtailed"
    assert self_use_value(DAY, Decimal("3"), table_from_home(home("gross_metering", **flat))) == 0, "all solar is sold anyway"
    assert self_use_value(DAY, Decimal("50"), table_from_home(home("no_export", **flat))) == Decimal("70.00"), "capped at import"


def traits(settlement: str, **kw) -> HomeTraits:
    h = home(settlement, **kw)
    mode = {"net_metering": ExportSettlement.NET_METERING, "net_billing": ExportSettlement.NET_BILLING,
            "no_export": ExportSettlement.NO_EXPORT, "gross_metering": ExportSettlement.GROSS}[settlement]
    return HomeTraits(export=mode, tod_tariff=bool(kw.get("tod_windows")), tariff=table_from_home(h),
                      sanctioned_load_kw=h.sanctioned_load_kw)


def surplus_items(home_traits_: HomeTraits, hist=None):
    hist = hist or HistorySummary(days=5, avg_solar_kwh=12.0, avg_consumption_kwh=18.0, avg_import_kwh=10.0, avg_export_kwh=4.0)
    got = build_candidates(inputs(optimizer=None, history=hist, home=home_traits_))
    return [c for c in got if c.kind is Kind.USE_SURPLUS]


@pytest.mark.parametrize("tod", [None, TOD])
def test_a_net_metering_home_is_not_told_to_use_its_surplus(tod):
    assert surplus_items(traits("net_metering", tod_windows=tod)) == []


@pytest.mark.parametrize("settlement", ["net_billing", "no_export"])
def test_where_self_use_beats_export_the_tip_carries_the_engines_rupee_value(settlement):
    t = traits(settlement)
    (item,) = surplus_items(t)
    expected = surplus_value_inr(t, HistorySummary(days=5, avg_solar_kwh=12.0, avg_consumption_kwh=18.0,
                                                   avg_import_kwh=10.0, avg_export_kwh=4.0), 4.2)
    assert item.impact.savings_inr == expected and expected >= 2.0 and item.impact.unverified
    assert item.facts["export_settlement"] == ("none" if settlement == "no_export" else settlement)
    assert "estimate" in item.body.lower()
    check = check_grounding({"observation": item.body}, facts=[item.facts])
    assert check.ok, check.ungrounded


def test_a_gross_metering_home_gets_no_surplus_tip():
    assert surplus_items(traits("gross_metering")) == []


def test_without_a_tariff_the_tip_falls_back_to_the_traits_gate_with_no_rupee_claim():
    assert surplus_items(HomeTraits(export=ExportSettlement.NET_METERING)) == []
    (item,) = surplus_items(HomeTraits(export=ExportSettlement.NET_BILLING))
    assert item.impact.savings_inr is None
    assert [c for c in build_candidates(inputs(optimizer=None, home=None)) if c.kind is Kind.USE_SURPLUS] == []


def test_home_traits_take_the_settlement_and_table_from_the_homes_settings():
    from tests.test_bill_tariff_agent import profile

    got = home_traits(profile(meter_type="Net metering"), home=home("net_billing"), on_date=date(2026, 11, 14))
    assert got.export is ExportSettlement.NET_BILLING and got.tariff.id == "home-tariff" and got.sanctioned_load_kw == Decimal("3")
    flat = home_traits(profile(meter_type="Net metering"), on_date=date(2026, 11, 14))
    assert flat.export is ExportSettlement.NET_METERING and flat.tariff.export.mode == "net_metering"
    assert home_traits(profile(grid_available=False), on_date=date(2026, 11, 14)).tariff is None
