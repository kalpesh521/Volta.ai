"""The Recommender engine: candidates, plan-tier gate, dedupe, ranking, cap. Pure: no database, no model, no clock."""
from __future__ import annotations

import copy
import random
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from app.agents_platform.ambient.history import DayTotals
from app.agents_platform.ambient.recommender.engine import (
    HISTORY_VALIDITY,
    PLAN_VALIDITY,
    Thresholds,
    build_candidates,
    dedupe_key,
    recommend,
    summarise_history,
)
from app.agents_platform.ambient.recommender.models import (
    MAX_RECOMMENDATIONS,
    OPTIMIZER_KINDS,
    ExportSettlement,
    HistorySummary,
    HomeTraits,
    Kind,
    RecommenderInputs,
)
from app.modules.assistant.domain.grounding import check_grounding

IST = ZoneInfo("Asia/Kolkata")
NOW = datetime(2026, 11, 14, 22, 0, tzinfo=IST)


def appliance(name="washing machine", saves=12.34, start="11:00", preferred="07:00", **kw):
    return {"name": name, "placed": True, "critical": False, "shifted": True, "start": start, "preferred_start": preferred,
            "saves_inr": saves, "energy_kwh": 0.6, **kw}


def optimizer_facts(*, verified=False, appliances=None, battery=True):
    facts = {
        "status": "feasible_heuristic",
        "tariff": {"tariff_verified": verified},
        "appliances": appliances if appliances is not None else [appliance(), appliance("water heater", 4.1, "12:00", "06:00")],
        "price": {"max_import_inr_per_kwh": 9.5},
    }
    if battery:
        facts["battery"] = {"discharge_windows": [{"window": "19:00-22:00", "kwh": 3.2}], "discharged_kwh": 3.2}
    return facts


def forecast_facts(**kw):
    facts = {
        "solar_kwh_next_24h": 12.0,
        "surplus_window": {"start": "2026-11-15T11:00+05:30", "end": "2026-11-15T14:00+05:30", "surplus_kwh": 4.2, "peak_surplus_kw": 1.6},
        "evening_deficit": {"date": "2026-11-15", "window": "18:00-23:00 local", "hours_covered": 5, "deficit_kwh": 3.1},
    }
    facts.update(kw)
    return facts


def history(days=5, solar=12.0, export=2.0):
    return HistorySummary(days=days, avg_solar_kwh=solar, avg_consumption_kwh=10.0, avg_import_kwh=4.0, avg_export_kwh=export)


# A home where every rule can pay off: a battery and a time-of-day tariff on net billing.
EVERY_RULE_PAYS = HomeTraits(battery_present=True, tod_tariff=True, export=ExportSettlement.NET_BILLING)


def inputs(**kw) -> RecommenderInputs:
    base = dict(
        now=NOW, forecast=forecast_facts(), optimizer=optimizer_facts(), history=history(), optimizer_allowed=True,
        home=EVERY_RULE_PAYS,
    )
    base.update(kw)
    return RecommenderInputs(**base)


def kinds(result):
    return [r.candidate.kind for r in result.items]


# ----------------------------------------------------------------------------- caps and ranking


def test_at_most_three_items_even_when_many_rules_fire():
    result = recommend(inputs(history=history(solar=12.0, export=6.0)))
    assert result.considered > MAX_RECOMMENDATIONS
    assert len(result.items) == MAX_RECOMMENDATIONS
    assert result.dropped_by_cap == result.considered - 3
    assert [r.rank for r in result.items] == [1, 2, 3]


def test_a_lower_configured_cap_wins_but_it_can_never_exceed_three():
    assert len(recommend(inputs(max_items=1)).items) == 1
    assert len(recommend(inputs(max_items=0)).items) == 0
    assert len(recommend(inputs(max_items=50)).items) == 3


def test_rupee_estimates_rank_above_kwh_only_items_and_bigger_beats_smaller():
    result = recommend(inputs(max_items=3))
    first, second, third = result.items
    assert first.candidate.kind is Kind.SHIFT_APPLIANCE and first.candidate.impact.savings_inr == 12.34
    assert second.candidate.kind is Kind.SHIFT_APPLIANCE and second.candidate.impact.savings_inr == 4.1
    assert third.candidate.impact.savings_inr is None, "kWh-only items come after every item that has a rupee estimate"


def test_among_kwh_only_items_the_larger_energy_comes_first():
    result = recommend(inputs(optimizer=None, optimizer_allowed=False, max_items=3))
    energy = [r.candidate.impact.energy_kwh for r in result.items]
    assert energy == sorted(energy, reverse=True)
    assert kinds(result)[0] is Kind.USE_SURPLUS  # 4.2 kWh beats 3.1 kWh


def test_the_order_never_depends_on_the_order_of_the_input():
    shuffled = optimizer_facts(appliances=[appliance("a", 5.0, "10:00"), appliance("b", 5.0, "11:00"), appliance("c", 5.0, "12:00")])
    orders = set()
    for seed in range(8):
        facts = copy.deepcopy(shuffled)
        random.Random(seed).shuffle(facts["appliances"])
        orders.add(tuple(r.candidate.dedupe_key for r in recommend(inputs(optimizer=facts)).items))
    assert len(orders) == 1, "ties are broken by a fixed rule, not by arrival order"


# ----------------------------------------------------------------------------- plan tier


def test_a_free_home_gets_no_optimizer_backed_item_even_if_optimizer_facts_are_passed_in():
    result = recommend(inputs(optimizer_allowed=False))
    assert not {r.candidate.kind for r in result.items} & OPTIMIZER_KINDS
    assert result.dropped_by_tier == 3  # two appliance shifts and the battery item
    assert result.items, "forecast and history items still come through"


def test_a_plus_home_gets_optimizer_items():
    assert Kind.SHIFT_APPLIANCE in kinds(recommend(inputs(optimizer_allowed=True)))


def test_every_optimizer_kind_is_declared_optimizer_backed():
    produced = {c.kind for c in build_candidates(inputs(history=history(export=6.0)))}
    optimizer_sourced = {c.kind for c in build_candidates(inputs()) if c.source.value == "optimizer"}
    assert optimizer_sourced == OPTIMIZER_KINDS and optimizer_sourced <= produced


# ----------------------------------------------------------------------------- dedupe


def test_advice_issued_recently_is_not_issued_again():
    first = recommend(inputs())
    seen = frozenset(r.candidate.dedupe_key for r in first.items)
    again = recommend(inputs(recent_keys=seen))
    assert not {r.candidate.dedupe_key for r in again.items} & seen
    assert again.dropped_as_duplicate >= len(seen)


def test_dedupe_happens_before_the_cap_so_fresh_advice_takes_the_free_slot():
    top = recommend(inputs()).items[0].candidate
    result = recommend(inputs(recent_keys=frozenset({top.dedupe_key})))
    assert len(result.items) == 3 and top.dedupe_key not in {r.candidate.dedupe_key for r in result.items}


def test_two_candidates_with_the_same_key_collapse_to_the_better_one():
    facts = optimizer_facts(appliances=[appliance("geyser", 3.0, "12:00"), appliance("Geyser", 9.0, "12:00")])
    result = recommend(inputs(optimizer=facts, forecast=None, history=None))
    shifts = [r.candidate for r in result.items if r.candidate.kind is Kind.SHIFT_APPLIANCE]
    assert len(shifts) == 1 and shifts[0].impact.savings_inr == 9.0


def test_the_key_is_the_advice_not_the_numbers():
    small = build_candidates(inputs(optimizer=optimizer_facts(appliances=[appliance(saves=5.0)])))
    large = build_candidates(inputs(optimizer=optimizer_facts(appliances=[appliance(saves=9.0)])))
    pick = lambda cs: next(c for c in cs if c.kind is Kind.SHIFT_APPLIANCE).dedupe_key  # noqa: E731
    assert pick(small) == pick(large), "the same advice a day later saves a little more; it is still the same advice"
    other_time = build_candidates(inputs(optimizer=optimizer_facts(appliances=[appliance(start="12:00")])))
    other_appliance = build_candidates(inputs(optimizer=optimizer_facts(appliances=[appliance("water heater")])))
    assert pick(other_time) != pick(small) and pick(other_appliance) != pick(small)
    assert dedupe_key(Kind.USE_SURPLUS, "11") != dedupe_key(Kind.EVENING_SHORTFALL, "11")


# ----------------------------------------------------------------------------- the unverified flag


def test_an_unverified_tariff_is_carried_to_every_optimizer_item_and_said_in_the_wording():
    for c in build_candidates(inputs(optimizer=optimizer_facts(verified=False))):
        if c.source.value == "optimizer":
            assert c.impact.unverified is True and "not an official tariff" in c.body


def test_a_verified_tariff_clears_the_flag_and_the_caveat():
    for c in build_candidates(inputs(optimizer=optimizer_facts(verified=True))):
        if c.source.value == "optimizer":
            assert c.impact.unverified is False and "official tariff" not in c.body


def test_a_missing_tariff_verdict_counts_as_unverified():
    facts = optimizer_facts()
    facts["tariff"] = {}
    assert next(c for c in build_candidates(inputs(optimizer=facts)) if c.kind is Kind.SHIFT_APPLIANCE).impact.unverified


def test_forecast_and_history_items_carry_no_rupee_figure_and_no_flag():
    for c in build_candidates(inputs(optimizer=None, history=history(export=6.0))):
        assert c.impact.savings_inr is None and c.impact.unverified is False


# ----------------------------------------------------------------------------- thresholds


def test_a_saving_below_the_threshold_is_not_worth_a_notification():
    assert not build_candidates(inputs(optimizer=optimizer_facts(appliances=[appliance(saves=1.9)], battery=False), forecast=None, history=None))
    assert build_candidates(inputs(optimizer=optimizer_facts(appliances=[appliance(saves=2.0)], battery=False), forecast=None, history=None))


@pytest.mark.parametrize("change", [{"critical": True}, {"placed": False}, {"shifted": False}, {"saves_inr": None}])
def test_critical_unplaced_unshifted_or_unpriced_appliances_are_never_advised(change):
    facts = optimizer_facts(appliances=[appliance(**change)], battery=False)
    assert not build_candidates(inputs(optimizer=facts, forecast=None, history=None))


def test_an_infeasible_or_empty_optimizer_result_gives_nothing():
    assert not build_candidates(inputs(optimizer={"status": "infeasible", "problems": ["x"]}, forecast=None, history=None))
    assert not build_candidates(inputs(optimizer={}, forecast=None, history=None))


def test_the_cloudy_day_rule_needs_history_and_a_real_drop():
    low = forecast_facts(solar_kwh_next_24h=7.0, surplus_window=None, evening_deficit=None)
    got = build_candidates(inputs(optimizer=None, forecast=low, history=history(solar=12.0, export=0.0)))
    cloudy = next(c for c in got if c.kind is Kind.CLOUDY_DAY)
    assert cloudy.impact.energy_kwh == 5.0 and cloudy.facts["shortfall_kwh"] == 5.0
    assert not build_candidates(inputs(optimizer=None, forecast=low, history=None))
    near = forecast_facts(solar_kwh_next_24h=8.5, surplus_window=None, evening_deficit=None)
    assert not build_candidates(inputs(optimizer=None, forecast=near, history=history(solar=12.0, export=0.0)))  # 70.8%, not a drop
    assert not build_candidates(inputs(optimizer=None, forecast=low, history=history(solar=1.0, export=0.0)))  # a home that makes little anyway


def test_the_self_consumption_rule_needs_a_high_export_share_over_at_least_two_days():
    assert [c.kind for c in build_candidates(inputs(optimizer=None, forecast=None, history=history(solar=10.0, export=4.0)))] == [Kind.RAISE_SELF_CONSUMPTION]
    assert not build_candidates(inputs(optimizer=None, forecast=None, history=history(solar=10.0, export=2.0)))
    assert not build_candidates(inputs(optimizer=None, forecast=None, history=history(days=1, solar=10.0, export=4.0)))


def test_surplus_and_evening_rules_need_enough_energy_to_matter():
    small = forecast_facts(
        surplus_window={"start": "2026-11-15T11:00+05:30", "end": "2026-11-15T12:00+05:30", "surplus_kwh": 0.9},
        evening_deficit={"deficit_kwh": 0.9},
    )
    assert not build_candidates(inputs(optimizer=None, history=None, forecast=small))
    assert len(build_candidates(inputs(optimizer=None, history=None, forecast=forecast_facts()))) == 2


# ----------------------------------------------------------------------------- gated on the home


def evening(home):
    return [c.kind for c in build_candidates(inputs(optimizer=None, history=None, home=home))].count(Kind.EVENING_SHORTFALL)


def self_use(home):
    got = build_candidates(inputs(optimizer=None, forecast=None, history=history(solar=10.0, export=4.0), home=home))
    return [c.kind for c in got].count(Kind.RAISE_SELF_CONSUMPTION)


def test_the_evening_tip_needs_a_battery_or_a_time_of_day_tariff():
    on_grid_flat = HomeTraits(battery_present=False, tod_tariff=False, export=ExportSettlement.NET_METERING)
    assert evening(on_grid_flat) == 0, "an on-grid home without battery on a flat tariff pays the same at 19:00 as at 12:00"
    assert evening(HomeTraits(battery_present=True)) == 1
    assert evening(HomeTraits(tod_tariff=True)) == 1
    assert evening(None) == 0, "unknown homes get no gated advice"


@pytest.mark.parametrize(
    "home, fires",
    [
        (HomeTraits(export=ExportSettlement.NET_METERING), False),  # export offsets import 1:1 at retail
        (HomeTraits(export=ExportSettlement.GROSS), False),  # every unit is sold anyway
        (HomeTraits(export=ExportSettlement.UNKNOWN), False),
        (HomeTraits(export=ExportSettlement.NET_BILLING), True),  # export earns less than retail
        (HomeTraits(export=ExportSettlement.NO_EXPORT), True),
        (HomeTraits(export=ExportSettlement.NET_METERING, tod_tariff=True), True),
        (None, False),
    ],
)
def test_the_self_consumption_tip_needs_export_to_be_worth_less_than_retail(home, fires):
    assert self_use(home) == int(fires)


def test_custom_thresholds_apply():
    t = Thresholds(min_savings_inr=20.0)
    assert not [c for c in build_candidates(inputs(), t) if c.kind is Kind.SHIFT_APPLIANCE]


def test_no_signals_means_no_recommendations():
    result = recommend(inputs(forecast=None, optimizer=None, history=None))
    assert result.items == () and result.considered == 0


# ----------------------------------------------------------------------------- validity and honesty of the numbers


def test_validity_windows_open_now_and_last_a_day_for_plans_and_three_days_for_history():
    for c in build_candidates(inputs(history=history(export=6.0))):
        assert c.valid_from == NOW
        assert c.valid_until == NOW + (HISTORY_VALIDITY if c.source.value == "history" else PLAN_VALIDITY)
        assert c.valid_until.tzinfo is not None


def test_every_number_in_the_wording_is_traceable_to_the_facts_it_came_from():
    low = forecast_facts(solar_kwh_next_24h=7.0)
    for c in build_candidates(inputs(forecast=low, history=history(solar=12.0, export=6.0))):
        check = check_grounding({"observation": c.body}, facts=[c.facts])
        assert check.ok, f"{c.kind}: {check.ungrounded} in {c.body!r}"
        assert len(c.title) <= 120 and len(c.body) <= 400


def test_summarise_history_averages_only_days_with_readings():
    days = [
        DayTotals(date(2026, 11, 10), 10.0, 8.0, 2.0, 4.0, reading_count=288),
        DayTotals(date(2026, 11, 11), 14.0, 10.0, 4.0, 8.0, reading_count=288),
        DayTotals(date(2026, 11, 12), 0.0, 0.0, 0.0, 0.0, reading_count=0),
    ]
    summary = summarise_history(days)
    assert summary.days == 2 and summary.avg_solar_kwh == 12.0 and summary.avg_export_kwh == 6.0
    assert summary.export_share_percent == 50.0
    assert summarise_history([]) is None and summarise_history(days[2:]) is None
    assert HistorySummary(1, 0.0, 1.0, 1.0, 0.0).export_share_percent is None
