"""Insights forecast: the band and its day total, the battery plan, the best appliance times, per-section honesty, the API."""
from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.agents_platform.agents.optimizer.models import ApplianceSchedule, BatterySpec
from app.agents_platform.insights.build import best_times, day_total, forecast_points
from app.agents_platform.insights.service import NOT_IN_PLAN_NOTE, NO_FORECAST_NOTE, InsightsService
from app.ai.config import AISettings
from tests.assistant_helpers import auth_headers
from tests.test_forecast_agent import NOW
from tests.test_optimizer_agent import FakeData

IST = ZoneInfo("Asia/Kolkata")
T0 = datetime(2026, 11, 15, 6, 0, tzinfo=IST)


def settings() -> AISettings:
    return AISettings(_env_file=None, AI_FORECAST_WEATHER_ENABLED=False)


def service(data=None) -> InsightsService:
    return InsightsService(data=data or FakeData(), settings=settings(), clock=lambda: NOW)


# ----------------------------------------------------------------------------- pure mapping


def hourly(n=4):
    return {"hourly": [
        {"t": (T0 + timedelta(hours=i)).isoformat(timespec="minutes"), "solar_kw": 1.25 * i, "solar_kw_p10": i, "solar_kw_p90": 1.5 * i}
        for i in range(n)
    ]}


def test_points_keep_the_band_and_the_day_total_is_exactly_the_sum_of_the_curve():
    points = forecast_points(hourly(4), hours=3)
    assert [p.hour for p in points] == ["06:00", "07:00", "08:00"]
    assert [(p.low, p.likely, p.high) for p in points] == [(0, 0, 0), (1, 1.25, 1.5), (2, 2.5, 3.0)]
    assert day_total(points, "likely") == 3.8  # 0 + 1.25 + 2.5, not a separately computed figure
    assert day_total([], "likely") is None


def schedule(name, *, start_h, preferred_h, saves, shifted=True, critical=False, placed=True):
    start = T0 + timedelta(hours=start_h)
    return ApplianceSchedule(
        name=name, rated_kw=1.0, duration_slots=1, critical=critical, must_run=False, placed=placed,
        start_slot=start_h, start=start if placed else None, end=start + timedelta(hours=1) if placed else None,
        preferred_start_slot=preferred_h, preferred_start=T0 + timedelta(hours=preferred_h), shifted=shifted,
        saves_inr=saves, preferred_feasible=saves is not None,
    )


class Result:
    def __init__(self, appliances):
        self.appliances = appliances
        self.slots = (type("S", (), {"start": T0})(),)


def test_best_times_rank_by_saving_per_run_skip_critical_and_unplaced_and_cap_at_three():
    plan = Result([
        schedule("washing machine", start_h=6, preferred_h=1, saves=12.345),
        schedule("water heater", start_h=5, preferred_h=0, saves=4.0),
        schedule("pump", start_h=2, preferred_h=2, saves=0.0, shifted=False),
        schedule("ev charger", start_h=20, preferred_h=19, saves=30.0),
        schedule("fridge", start_h=1, preferred_h=1, saves=50.0, critical=True),
        schedule("dryer", start_h=1, preferred_h=1, saves=None, placed=False),
    ])
    out = best_times(plan, unverified=True)
    assert [b.appliance for b in out] == ["Ev charger", "Washing machine", "Water heater"]
    assert out[1].saving_inr == 12.35 and out[1].window == "12:00-13:00" and out[1].usual_start == "07:00"
    assert out[0].window == "02:00 tomorrow-03:00", "a run after midnight says so"
    assert all(b.unverified and "illustrative" in b.basis for b in out)
    already = best_times(Result([schedule("pump", start_h=2, preferred_h=2, saves=0.0, shifted=False)]), unverified=True)
    assert already[0].saving_inr == 0.0 and "already the cheapest" in already[0].basis and "illustrative" not in already[0].basis


# ----------------------------------------------------------------------------- the service, on the real agents


async def test_a_plus_home_with_a_battery_gets_the_band_a_battery_curve_and_best_times():
    out = await service().forecast("home_x", hours=24, optimizer_allowed=True)

    assert out.forecast_status == "ok" and len(out.points) == 24
    assert out.expected_kwh == round(sum(p.likely for p in out.points), 1)
    assert out.expected_kwh_low <= out.expected_kwh <= out.expected_kwh_high
    assert out.plan_status == "ok" and out.battery_plan is not None
    plan = out.battery_plan
    assert plan.reserve_percent == 20.0 and plan.points[0].soc == 50.0 and len(plan.points) == 25
    assert all(plan.reserve_percent - 0.5 <= p.soc <= 100.0 for p in plan.points), "the plan never dips under the reserve"
    assert 1 <= len(out.best_times) <= 3 and {b.appliance for b in out.best_times} <= {"Washing machine", "Water heater"}


async def test_a_home_without_a_battery_gets_no_battery_curve_but_still_its_appliance_times():
    out = await service(FakeData(battery=False)).forecast("home_x", optimizer_allowed=True)
    assert out.plan_status == "ok" and out.battery_plan is None and out.best_times


async def test_a_free_home_gets_the_forecast_and_no_plan_and_the_optimizer_is_never_run(monkeypatch):
    from app.agents_platform.agents.optimizer.agent import OptimizerAgent

    async def boom(self, call):
        raise AssertionError("the optimizer must not run for a free home")

    monkeypatch.setattr(OptimizerAgent, "plan", boom)
    out = await service().forecast("home_x", optimizer_allowed=False)
    assert out.forecast_status == "ok" and out.points
    assert out.plan_status == "not_in_plan" and out.plan_note == NOT_IN_PLAN_NOTE and out.battery_plan is None and out.best_times == []


async def test_missing_inputs_are_a_note_on_their_own_section_never_a_failed_page():
    from app.modules.energy.schemas import HomeLocationOut
    from tests.test_optimizer_agent import full_live

    no_place = await service(FakeData(live_value=full_live(HomeLocationOut(name="x")))).forecast("home_x", optimizer_allowed=True)
    assert no_place.forecast_status == "unavailable" and no_place.forecast_note == NO_FORECAST_NOTE and no_place.points == []
    assert no_place.expected_kwh is None and no_place.plan_status == "unavailable" and "location" in no_place.plan_note

    no_price = await service(FakeData(bill=None, tariff_rate=None)).forecast("home_x", optimizer_allowed=True)
    assert no_price.forecast_status == "ok" and no_price.plan_status == "unavailable" and "tariff" in no_price.plan_note


async def test_a_failing_store_is_reported_per_section():
    out = await service(FakeData(error=OSError("down"))).forecast("home_x", optimizer_allowed=True)
    assert out.forecast_status == "unavailable" and out.forecast_note and out.plan_status == "unavailable" and out.plan_note


@pytest.mark.parametrize("hours", [6, 36])
async def test_the_horizon_follows_the_request(hours):
    out = await service().forecast("home_x", hours=hours, optimizer_allowed=False)
    assert len(out.points) == hours


def test_battery_plan_needs_a_battery_in_the_result():
    from app.agents_platform.insights.build import battery_plan

    empty = type("R", (), {"slots": (), "totals": None})()
    assert battery_plan(empty, BatterySpec(usable_capacity_kwh=5, current_soc_percent=50, max_charge_kw=2, max_discharge_kw=2)) is None


# ----------------------------------------------------------------------------- HTTP


async def test_the_endpoint_needs_a_login_and_a_finished_home_and_validates_hours(client):
    assert (await client.get("/energy/me/forecast")).status_code == 401
    headers = await auth_headers(client, "insights-noboard@example.com")
    assert (await client.get("/energy/me/forecast", headers=headers)).status_code == 403
    assert (await client.get("/energy/me/forecast?hours=0", headers=headers)).status_code in (400, 403)


async def test_another_users_home_is_a_404(client):
    from tests.onboarding_helpers import complete_hybrid_onboarding

    owner = await auth_headers(client, "insights-owner@example.com")
    household_id = await complete_hybrid_onboarding(client, owner)
    stranger = await auth_headers(client, "insights-stranger@example.com")
    await complete_hybrid_onboarding(client, stranger)
    assert (await client.get(f"/energy/me/forecast?household_id={household_id}", headers=stranger)).status_code == 404
    response = await client.get("/energy/me/forecast?hours=49", headers=owner)
    assert response.status_code == 400
