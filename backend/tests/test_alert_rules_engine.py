"""The alert rules of `domain/alerts.py`: thresholds, sustain windows, hysteresis, cooldowns and the daily judgement."""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from app.modules.assistant.domain import alerts
from app.modules.assistant.domain.alerts import (
    AlertState,
    HomeAlertProfile,
    Observation,
    category_for,
    evaluate_home,
    expected_solar_kw,
    is_grid_down,
)

# 12:00 IST in Pune on a clear December day.
NOON = datetime(2026, 12, 4, 6, 30, tzinfo=timezone.utc)
NIGHT = datetime(2026, 12, 4, 17, 30, tzinfo=timezone.utc)  # 23:00 IST

HYBRID = HomeAlertProfile(
    battery_present=True,
    reserve_percent=20.0,
    grid_connected=True,
    solar_kwp=4.0,
    inverter_kw=5.0,
    sanctioned_load_kw=5.0,
    latitude=18.52,
    longitude=73.86,
)
ON_GRID = replace(HYBRID, battery_present=False)
OFF_GRID = replace(HYBRID, grid_connected=False, sanctioned_load_kw=None)


def obs(at: datetime, **kw) -> Observation:
    base = dict(
        data_quality="good",
        grid_status="available",
        soc_percent=80.0,
        import_kw=0.3,
        voltage_v=231.0,
        frequency_hz=50.0,
        solar_kw=2.2,
        radiation_wm2=750.0,
        solar_today_kwh=8.0,
        home_today_kwh=6.0,
    )
    base.update(kw)
    return Observation(reading_at=at, **base)


def run(profile, series, state=None, *, lag=timedelta(0)):
    """Evaluate a series of (time, observation kwargs); return the kinds fired at each step and the final state."""
    state = state or AlertState()
    fired: list[list[str]] = []
    for at, kw in series:
        drafts, state = evaluate_home(profile, obs(at, **kw), state, at + lag)
        fired.append([d.kind for d in drafts])
    return fired, state


def every(minutes: int, count: int, start=NIGHT, **kw):
    return [(start + timedelta(minutes=minutes * i), kw) for i in range(count)]


def kinds(fired, *, updates=False):
    """Every kind fired, alerts only unless `updates` (the night-time steps also post the daily summary)."""
    return [k for step in fired for k in step if updates or category_for(k) == "alert"]


# ---- low battery --------------------------------------------------------------------------------------------------------
def test_reaching_reserve_with_the_grid_up_is_normal_hybrid_behaviour_not_an_alert():
    fired, _ = run(HYBRID, every(1, 30, soc_percent=20.0))
    assert kinds(fired) == []


def test_low_battery_is_critical_only_in_a_power_cut_within_5_points_of_reserve():
    fired, _ = run(HYBRID, [(NIGHT, dict(soc_percent=25.1, grid_status="outage"))])
    assert "low_battery" not in kinds(fired)
    fired, _ = run(HYBRID, [(NIGHT, dict(soc_percent=25.0, grid_status="outage"))])
    assert "low_battery" in kinds(fired)
    assert alerts.priority_for("low_battery") == "critical"


@pytest.mark.parametrize(("recover_to", "rearmed"), [(29.9, False), (30.0, True)])
def test_low_battery_rearms_only_after_soc_rises_5_points_above_the_trigger(recover_to, rearmed):
    series = [
        (NIGHT, dict(soc_percent=24.0, grid_status="outage")),
        (NIGHT + timedelta(hours=1), dict(soc_percent=recover_to, grid_status="available")),
        (NIGHT + timedelta(hours=3), dict(soc_percent=24.0, grid_status="outage")),
    ]
    fired, _ = run(HYBRID, series)
    assert kinds(fired).count("low_battery") == (2 if rearmed else 1)


def test_low_battery_does_not_refire_while_it_hovers_at_the_trigger():
    socs = [25.0, 25.5, 24.8, 26.0, 25.0, 24.0]
    fired, _ = run(HYBRID, [(NIGHT + timedelta(minutes=i), dict(soc_percent=s, grid_status="outage")) for i, s in enumerate(socs)])
    assert kinds(fired).count("low_battery") == 1


def test_low_battery_cooldown_blocks_a_quick_second_firing_even_when_rearmed():
    series = [
        (NIGHT, dict(soc_percent=24.0, grid_status="outage")),
        (NIGHT + timedelta(minutes=10), dict(soc_percent=40.0, grid_status="available")),
        (NIGHT + timedelta(minutes=20), dict(soc_percent=24.0, grid_status="outage")),
        (NIGHT + timedelta(minutes=70), dict(soc_percent=24.0, grid_status="outage")),
    ]
    fired, _ = run(HYBRID, series)
    assert [("low_battery" in step) for step in fired] == [True, False, False, True]


def test_an_on_grid_home_without_battery_never_gets_battery_alerts():
    fired, _ = run(ON_GRID, every(1, 5, soc_percent=0.0, grid_status="outage"))
    assert not {"low_battery", "battery_below_reserve"} & set(kinds(fired))


def test_an_off_grid_home_counts_as_grid_unavailable_and_gets_no_grid_alerts():
    fired, _ = run(OFF_GRID, [(NIGHT, dict(soc_percent=22.0, grid_status="off_grid", voltage_v=0.0))])
    assert kinds(fired) == ["low_battery"]


def test_battery_below_reserve_with_grid_up_is_info_once_a_day():
    fired, _ = run(HYBRID, every(60, 6, soc_percent=14.0))
    assert kinds(fired) == ["battery_below_reserve"]
    assert alerts.priority_for("battery_below_reserve") == "info"


# ---- grid -------------------------------------------------------------------------------------------------------------
def test_outage_then_restore_fires_once_each_with_the_duration():
    series = [(NIGHT + timedelta(minutes=i), dict(grid_status="outage", voltage_v=0.0)) for i in range(5)]
    series.append((NIGHT + timedelta(minutes=80), dict(grid_status="available")))
    state = AlertState()
    out = []
    for at, kw in series:
        drafts, state = evaluate_home(HYBRID, obs(at, **kw), state, at)
        out += [d for d in drafts if category_for(d.kind) == "alert"]
    assert [d.kind for d in out] == ["grid_outage", "grid_restored"]
    assert "1 h 20 min" in out[1].body


def test_on_grid_outage_copy_explains_anti_islanding():
    fired_drafts, _ = evaluate_home(ON_GRID, obs(NIGHT, grid_status="outage"), AlertState(), NIGHT)
    assert "line-worker safety" in fired_drafts[0].body


def test_backend_and_frontend_grid_down_vocabulary():
    for status in ("outage", "OFF", "disconnected", "islanded", "down", "offline", "unavailable"):
        assert is_grid_down(status)
    for status in ("available", "off_grid", "", None):
        assert not is_grid_down(status)


@pytest.mark.parametrize(("volts", "fires"), [(206.9, True), (207.0, False), (253.0, False), (253.1, True)])
def test_voltage_band_boundaries_after_10_minutes(volts, fires):
    fired, _ = run(HYBRID, every(1, 11, voltage_v=volts))
    assert ("grid_voltage_out_of_band" in kinds(fired)) is fires


def test_voltage_needs_10_minutes_sustained_and_a_dip_resets_the_timer():
    fired, _ = run(HYBRID, every(1, 10, voltage_v=260.0))  # 0..9 minutes
    assert "grid_voltage_out_of_band" not in kinds(fired)
    series = every(1, 6, voltage_v=260.0) + every(1, 1, start=NIGHT + timedelta(minutes=6), voltage_v=240.0)
    series += every(1, 10, start=NIGHT + timedelta(minutes=7), voltage_v=260.0)
    fired, _ = run(HYBRID, series)
    assert "grid_voltage_out_of_band" not in kinds(fired)


def test_voltage_hysteresis_needs_2_volts_inside_the_band_to_rearm():
    base = every(1, 11, voltage_v=255.0)
    hover = every(1, 3, start=NIGHT + timedelta(minutes=11), voltage_v=252.0)  # inside the band but not by 2 V
    again = every(1, 11, start=NIGHT + timedelta(hours=2), voltage_v=255.0)
    fired, _ = run(HYBRID, base + hover + again)
    assert kinds(fired).count("grid_voltage_out_of_band") == 1
    settle = every(1, 3, start=NIGHT + timedelta(minutes=11), voltage_v=250.0)
    fired, _ = run(HYBRID, base + settle + again)
    assert kinds(fired).count("grid_voltage_out_of_band") == 2


@pytest.mark.parametrize(("hz", "fires"), [(49.49, True), (49.5, False), (50.5, False), (50.51, True)])
def test_frequency_band_boundaries_after_5_minutes(hz, fires):
    fired, _ = run(HYBRID, every(1, 6, frequency_hz=hz))
    assert ("grid_frequency_out_of_band" in kinds(fired)) is fires
    fired, _ = run(HYBRID, every(1, 5, frequency_hz=49.0))  # 0..4 minutes: not yet
    assert "grid_frequency_out_of_band" not in kinds(fired)


def test_voltage_and_frequency_are_not_judged_during_an_outage():
    fired, _ = run(HYBRID, every(1, 20, grid_status="outage", voltage_v=0.0, frequency_hz=0.0))
    assert not {"grid_voltage_out_of_band", "grid_frequency_out_of_band"} & set(kinds(fired))


def test_high_import_is_80_percent_of_sanctioned_load_for_15_minutes():
    fired, _ = run(HYBRID, every(1, 16, import_kw=4.0))  # exactly 80 % of 5 kW: not above
    assert "high_grid_import" not in kinds(fired)
    fired, _ = run(HYBRID, every(1, 15, import_kw=4.1))  # 0..14 minutes
    assert "high_grid_import" not in kinds(fired)
    fired, _ = run(HYBRID, every(1, 16, import_kw=4.1))
    assert kinds(fired) == ["high_grid_import"]


def test_an_ordinary_evening_import_of_1_5_kw_is_not_an_alert():
    fired, _ = run(HYBRID, every(1, 120, import_kw=1.5))
    assert kinds(fired) == []


def test_no_sanctioned_load_means_no_import_alert():
    fired, _ = run(replace(HYBRID, sanctioned_load_kw=None), every(1, 30, import_kw=9.0))
    assert "high_grid_import" not in kinds(fired)


# ---- health -----------------------------------------------------------------------------------------------------------
# inverter_offline is a real-inverter alert: a connector home (polled every 5-15 min, stale after 2 x 30 min) only.
def test_inverter_offline_after_an_hour_of_connector_silence_in_daylight_only():
    reading = obs(NOON - timedelta(minutes=61), data_source="solaredge")
    drafts, _ = evaluate_home(HYBRID, reading, AlertState(), NOON)
    assert "inverter_offline" in [d.kind for d in drafts]
    drafts, _ = evaluate_home(HYBRID, obs(NOON - timedelta(minutes=59), data_source="solaredge"), AlertState(), NOON)
    assert "inverter_offline" not in [d.kind for d in drafts]
    drafts, _ = evaluate_home(HYBRID, obs(NIGHT - timedelta(hours=3), data_source="solaredge"), AlertState(), NIGHT)
    assert drafts == []


def test_inverter_offline_clears_when_data_returns_and_can_fire_again():
    state = AlertState()
    _, state = evaluate_home(HYBRID, obs(NOON - timedelta(minutes=70), data_source="fronius"), state, NOON)
    assert "inverter_offline" in state.latched
    later = NOON + timedelta(minutes=1)
    _, state = evaluate_home(HYBRID, obs(later, data_source="fronius"), state, later)
    assert "inverter_offline" not in state.latched


def test_stale_data_raises_no_level_alerts():
    drafts, _ = evaluate_home(HYBRID, obs(NIGHT - timedelta(minutes=10), grid_status="outage", soc_percent=5.0), AlertState(), NIGHT)
    assert drafts == []


def test_sensor_offline_needs_5_minutes_of_bad_quality():
    fired, _ = run(HYBRID, every(1, 5, data_quality="degraded"))
    assert "sensor_offline" not in kinds(fired)
    fired, _ = run(HYBRID, every(1, 6, data_quality="degraded"))
    assert "sensor_offline" in kinds(fired)


# ---- solar ------------------------------------------------------------------------------------------------------------
def test_expected_power_uses_kwp_irradiance_and_clips_at_the_inverter():
    assert expected_solar_kw(1000.0, HYBRID) == pytest.approx(3.0)
    assert expected_solar_kw(1000.0, replace(HYBRID, solar_kwp=10.0)) == 5.0
    assert expected_solar_kw(None, HYBRID) is None


def test_solar_low_is_a_ratio_held_for_30_minutes():
    # expected at 750 W/m2 = 4 * 0.75 * 0.75 = 2.25 kW; 1.0 kW is 44 %
    fired, _ = run(HYBRID, every(1, 30, start=NOON, solar_kw=1.0))
    assert "solar_generation_low" not in kinds(fired)
    fired, _ = run(HYBRID, every(1, 31, start=NOON, solar_kw=1.0))
    assert kinds(fired).count("solar_generation_low") == 1
    fired, _ = run(HYBRID, every(1, 40, start=NOON, solar_kw=1.2))  # 53 %: fine
    assert "solar_generation_low" not in kinds(fired)


def test_solar_low_counts_curtailment_and_is_suppressed_by_bad_data_or_outage():
    fired, _ = run(HYBRID, every(1, 40, start=NOON, solar_kw=0.5, curtailed_kw=1.5))
    assert "solar_generation_low" not in kinds(fired)
    fired, _ = run(HYBRID, every(1, 40, start=NOON, solar_kw=0.0, data_quality="degraded"))
    assert "solar_generation_low" not in kinds(fired)
    fired, _ = run(HYBRID, every(1, 40, start=NOON, solar_kw=0.0, grid_status="outage"))
    assert "solar_generation_low" not in kinds(fired)


def _day(solar_today: float, **kw):
    """A full day of readings every 10 minutes from 00:00 IST, radiation following the sun, ending at 21:00 IST."""
    start = datetime(2026, 12, 4, 0, 0, tzinfo=timezone(timedelta(hours=5, minutes=30))).astimezone(timezone.utc)
    series = []
    for i in range(0, 21 * 6 + 1):
        at = start + timedelta(minutes=10 * i)
        elev = alerts.sun_elevation_deg(at, HYBRID)
        radiation = max(0.0, 1000.0 * max(0.0, elev) / 90.0 * 1.6)
        series.append((at, dict(radiation_wm2=radiation, solar_today_kwh=solar_today, solar_kw=0.0, **kw)))
    return series


def test_underperformance_once_after_sunset_below_70_percent_of_expected():
    fired, state = run(HYBRID, _day(solar_today=1.0))
    assert kinds(fired).count("underperformance") == 1
    assert state.expected_kwh > 5
    fired, state = run(HYBRID, _day(solar_today=state.expected_kwh * 0.75))
    assert "underperformance" not in kinds(fired)


def test_underperformance_is_suppressed_when_the_day_had_bad_data():
    series = _day(solar_today=1.0)
    at, kw = series[70]
    series[70] = (at, {**kw, "data_quality": "missing"})
    fired, state = run(HYBRID, series)
    assert state.day_unreliable and "underperformance" not in kinds(fired)


def test_underperformance_is_suppressed_after_a_daytime_gap():
    series = [step for i, step in enumerate(_day(solar_today=1.0)) if not 70 <= i < 75]
    fired, state = run(HYBRID, series)
    assert state.day_unreliable and "underperformance" not in kinds(fired)


def test_daily_summary_once_after_20_00_and_it_is_an_update():
    fired, _ = run(HYBRID, _day(solar_today=9.0))
    assert kinds(fired, updates=True).count("daily_energy_summary_ready") == 1
    assert category_for("daily_energy_summary_ready") == "update"
    assert category_for("recommendation_ready") == "update"
    assert category_for("low_battery") == "alert"


def test_state_round_trips_as_json():
    _, state = run(HYBRID, every(1, 3, voltage_v=260.0, grid_status="available"))
    again = AlertState.model_validate(state.model_dump(mode="json"))
    assert again == state


def test_evaluate_does_not_mutate_the_given_state():
    state = AlertState()
    evaluate_home(HYBRID, obs(NIGHT, grid_status="outage"), state, NIGHT)
    assert state == AlertState()


def test_migration_freezes_the_same_deduped_kinds():
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "alembic/versions/2026120403_alerts_state_and_preferences.py"
    spec = importlib.util.spec_from_file_location("m2026120403", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module._KINDS == alerts.DEDUPED_ALERT_KINDS


def test_a_connector_polling_every_20_minutes_keeps_the_day_reliable():
    # A polled inverter connector reports every 15-20 min. That gap is normal for it, not missing data.
    series = [(at, {**kw, "data_source": "solaredge"}) for i, (at, kw) in enumerate(_day(solar_today=1.0)) if i % 2 == 0]
    fired, state = run(HYBRID, series)
    assert not state.day_unreliable and kinds(fired).count("underperformance") == 1
    # The same gap from the simulator still means data went missing.
    sim = [(at, {**kw, "data_source": "simulator"}) for i, (at, kw) in enumerate(_day(solar_today=1.0)) if i % 2 == 0]
    fired, state = run(HYBRID, sim)
    assert state.day_unreliable and "underperformance" not in kinds(fired)
