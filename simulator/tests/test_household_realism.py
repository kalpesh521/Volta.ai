"""Realism checks: indoor thermal mass, season-aware AC, cloud ramps, battery/inverter limits, yield."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from simulator.clients.weather import fallback_weather
from simulator.config import SimulatorConfig
from simulator.engines.battery import BatteryEngine
from simulator.engines.building import BuildingThermalModel
from simulator.engines.device import day_mean_temperature
from simulator.engines.energy_balance import dispatch_energy
from simulator.engines.solar import SolarGenerator
from simulator.models import WeatherRecord
from simulator.profile import apply_onboarding_profile
from simulator.scenarios import _auto_weights
from simulator.telemetry_generator import TelemetryGenerator

TZ = ZoneInfo("Asia/Kolkata")


def _cfg(**overrides) -> SimulatorConfig:
    base = dict(
        weather_mode="fallback",
        timezone="Asia/Kolkata",
        latitude=18.6298,
        longitude=73.7997,
        random_seed=42,
        simulation_interval_seconds=300,
        scenario="normal_day",
        random_grid_outages=False,
        persist_state=False,
    )
    base.update(overrides)
    return SimulatorConfig(**base)


async def _rows(gen: TelemetryGenerator, start: datetime, hours: float):
    step = timedelta(seconds=gen.config.simulation_interval_seconds)
    rows, ts = [], start
    for _ in range(int(hours * 3600 / step.total_seconds())):
        rows.append((ts, (await gen.step(ts)).model_dump()))
        ts += step
    return rows


def _ac_kw(row: dict) -> float:
    return sum(d["current_power_kw"] for d in row["devices"] if d["device_type"] == "air_conditioner")


def _hourly_load(rows) -> list[float]:
    hourly = [0.0] * 24
    for ts, row in rows:
        hourly[ts.hour] += row["home_load_power_kw"]
    return hourly


# ---- regression pins: yield and energy balance ------------------------------------------


def test_annual_specific_yield_stays_in_the_pune_band():
    """Default 5 kWp array in Pimpri-Chinchwad: 1300–1550 kWh/kWp/yr (PVGIS ≈ 1450)."""
    config = _cfg()
    solar = SolarGenerator(config)
    step = timedelta(minutes=30)
    ts = datetime(2025, 1, 1, tzinfo=TZ)
    end = ts.replace(year=2026)
    energy = 0.0
    while ts < end:
        energy += solar.compute(ts, fallback_weather(ts, config)).ac_kw * step.total_seconds() / 3600.0
        ts += step
    assert 1300.0 <= energy / config.solar_capacity_kwp <= 1550.0


@pytest.mark.asyncio
async def test_ac_bus_balances_every_tick_including_outages():
    gen = TelemetryGenerator(_cfg(random_grid_outages=True, grid_outage_window="19:00-20:30"))
    for _, row in await _rows(gen, datetime(2025, 4, 20, tzinfo=TZ), 48):
        served = row["home_load_power_kw"] - row["unserved_load_kw"]
        residual = (
            row["solar_power_kw"] + row["grid_import_power_kw"] + row["battery_discharge_power_kw"]
            - served - row["grid_export_power_kw"] - row["battery_charge_power_kw"]
        )
        assert abs(residual) < 1e-3
        assert row["energy_balance_valid"]


# ---- season-aware cooling and thermal mass --------------------------------------------------


def test_day_mean_uses_the_daily_high_and_low():
    config = _cfg()
    afternoon = fallback_weather(datetime(2025, 12, 4, 15, 0, tzinfo=TZ), config)
    assert afternoon.temperature_max_today_c is not None and afternoon.temperature_min_today_c is not None
    mean = day_mean_temperature(afternoon, afternoon.timestamp)
    assert mean == pytest.approx(0.5 * (afternoon.temperature_max_today_c + afternoon.temperature_min_today_c))
    # A Pune December day averages ~21 °C even though 15:00 is near 29 °C.
    assert mean < 24.0 < afternoon.temperature_c


@pytest.mark.asyncio
async def test_december_has_no_ac_and_an_evening_peak():
    gen = TelemetryGenerator(_cfg())
    rows = await _rows(gen, datetime(2025, 12, 1, tzinfo=TZ), 24 * 7)
    assert max(_ac_kw(row) for _, row in rows) < 0.05
    hourly = _hourly_load(rows)
    evening = sum(hourly[18:22]) / 4
    assert evening > sum(hourly[10:17]) / 7
    assert evening > sum(hourly[6:9]) / 3
    assert 18 <= max(range(24), key=hourly.__getitem__) <= 22


@pytest.mark.asyncio
async def test_april_indoor_heat_lingers_at_night_and_load_peaks_in_the_evening():
    gen = TelemetryGenerator(_cfg())
    rows = await _rows(gen, datetime(2025, 4, 14, tzinfo=TZ), 24 * 4)
    nights = [(row["indoor_temperature_c"], row["weather"]["temperature_c"]) for ts, row in rows
              if ts.hour == 3 and ts.minute == 0 and ts.day > 14]
    for indoor, outdoor in nights:
        assert 27.5 <= indoor <= 32.0
        assert indoor - outdoor >= 3.0
    hourly = _hourly_load(rows[288:])
    assert 18 <= max(range(24), key=hourly.__getitem__) <= 22
    daily_kwh = sum(row["home_load_power_kw"] for _, row in rows[288:]) * 300 / 3600 / 3
    assert 12.0 <= daily_kwh <= 22.0
    # One 1.5 kW AC: used in the hot season, but not around the clock.
    ac_kwh = sum(_ac_kw(row) for _, row in rows[288:]) * 300 / 3600 / 3
    assert 2.0 <= ac_kwh <= 11.0


def test_indoor_temperature_lags_the_outdoor_swing():
    config = _cfg()
    building = BuildingThermalModel(config)
    ts = datetime(2025, 4, 10, tzinfo=TZ)
    indoor, outdoor = {}, {}
    for _ in range(48 * 12):
        weather = fallback_weather(ts, config)
        state = building.step(ts, weather)
        if ts.day == 11:
            indoor[ts] = state.indoor_c
            outdoor[ts] = weather.temperature_c
        ts += timedelta(minutes=5)
    peak_in = max(indoor, key=indoor.get)
    peak_out = max(outdoor, key=outdoor.get)
    assert (peak_in - peak_out) >= timedelta(hours=2)
    assert max(indoor.values()) - min(indoor.values()) < 0.7 * (max(outdoor.values()) - min(outdoor.values()))


def test_thermal_model_is_independent_of_tick_interval():
    config = _cfg()
    start = datetime(2025, 5, 3, tzinfo=TZ)
    results = []
    for minutes in (1, 15):
        building = BuildingThermalModel(config)
        ts = start
        while ts <= start + timedelta(hours=18):
            state = building.step(ts, fallback_weather(ts, config))
            ts += timedelta(minutes=minutes)
        results.append(state.indoor_c)
    assert results[0] == pytest.approx(results[1], abs=0.3)


# ---- cloud ramps -------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_clear_day_pv_has_no_minute_scale_jumps():
    gen = TelemetryGenerator(_cfg(simulation_interval_seconds=60))
    rows = await _rows(gen, datetime(2025, 12, 4, tzinfo=TZ), 24)
    assert all(row["weather"]["cloud_cover_percent"] <= 20.0 for _, row in rows)
    kwp = gen.config.solar_capacity_kwp
    daylight = [row for _, row in rows if row["weather"]["sun_elevation_deg"] > 5.0]
    jumps = [abs(b["solar_potential_kw"] - a["solar_potential_kw"]) for a, b in zip(daylight, daylight[1:])]
    assert max(jumps) < 0.15 * kwp
    assert not any(row["cloud_shadow"] for _, row in rows)


def _beam_weather(ts: datetime, cloud: float, code: int | None = 1) -> WeatherRecord:
    return WeatherRecord(
        timestamp=ts, temperature_c=30.0, humidity_percent=40.0, cloud_cover_percent=cloud,
        precipitation_mm=0.0, precipitation_probability_percent=0.0, wind_speed_kmh=5.0,
        shortwave_radiation_wm2=600.0, direct_radiation_wm2=300.0, diffuse_radiation_wm2=300.0,
        weather_code=code,
    )


def test_haze_dims_the_beam_smoothly_and_broken_cloud_preserves_the_mean():
    solar = SolarGenerator(_cfg())
    ts = datetime(2025, 3, 5, 12, 0, tzinfo=TZ)
    # Hazy, almost cloudless sky: DNI at 45 % of clear-sky — no square-wave shadows.
    beam, shadow = solar._beam_with_shadows(ts, _beam_weather(ts, 5.0), 400.0, 900.0)
    assert beam == 400.0 and not shadow
    # Fog never casts moving shadows either.
    assert solar._beam_with_shadows(ts, _beam_weather(ts, 50.0, code=45), 400.0, 900.0) == (400.0, False)
    # Broken cloud: shadows come and go but the hour's mean DNI is kept.
    beams = [solar._beam_with_shadows(ts + timedelta(seconds=15 * i), _beam_weather(ts, 50.0), 400.0, 900.0)
             for i in range(2400)]
    mean = sum(b for b, _ in beams) / len(beams)
    assert mean == pytest.approx(400.0, rel=0.1)
    assert any(s for _, s in beams) and not all(s for _, s in beams)
    assert max(b for b, _ in beams) <= 900.0


# ---- battery and inverter limits --------------------------------------------------------------------


def test_battery_power_is_limited_by_c_rate_and_inverter():
    small = BatteryEngine(_cfg(battery_capacity_kwh=5.0, battery_usable_capacity_kwh=5.0, battery_c_rate=0.5,
                               battery_max_charge_power_kw=5.0, battery_max_discharge_power_kw=5.0,
                               initial_battery_soc_percent=50.0))
    assert small.max_charge_kw() == pytest.approx(2.5)
    assert small.max_discharge_kw() == pytest.approx(2.5)
    big = BatteryEngine(_cfg(battery_capacity_kwh=15.0, battery_usable_capacity_kwh=15.0,
                             battery_max_charge_power_kw=8.0, battery_max_discharge_power_kw=8.0,
                             inverter_capacity_kw=3.6, initial_battery_soc_percent=50.0))
    assert big.max_charge_kw() == pytest.approx(3.6)
    assert big.max_discharge_kw() == pytest.approx(3.6)


def test_onboarding_profile_values_are_honoured_without_a_second_reserve():
    profile = {
        "household_id": "h1", "solar_capacity_kwp": 5.0, "inverter_capacity_kw": 5.0,
        "battery_present": True, "battery_capacity_kwh": 10.0, "battery_usable_capacity_kwh": 9.5,
        "battery_minimum_soc_percent": 20.0, "battery_max_charge_power_kw": 5.0,
        "battery_max_discharge_power_kw": 5.0, "grid_available": True, "zero_export_mode": False,
        "devices": [], "system_type": "Hybrid",
    }
    config = apply_onboarding_profile(_cfg(initial_battery_soc_percent=100.0), profile)
    battery = BatteryEngine(config)
    battery.soh_percent = 100.0
    # Reserve applied once: (100 − 20) % of the 9.5 kWh usable window.
    assert battery.energy_available_kwh() == pytest.approx(0.8 * 9.5)
    battery.soc_percent = 50.0
    assert battery.max_charge_kw() == pytest.approx(5.0)
    assert battery.max_discharge_kw() == pytest.approx(5.0)


def test_inverter_ac_output_cap_applies_with_the_grid_up():
    flows = dispatch_energy(
        solar_kw=4.0, load_kw=8.0, max_charge_kw=5.0, max_discharge_kw=5.0, grid_available=True,
        zero_export_mode=False, zero_export_limit_kw=0.0, battery_can_charge_from_grid=False,
        inverter_ac_limit_kw=5.0,
    )
    assert flows.solar_to_home_kw == pytest.approx(4.0)
    assert flows.battery_to_home_kw == pytest.approx(1.0)
    assert flows.grid_to_home_kw == pytest.approx(3.0)


def test_cold_discharge_is_not_reported_as_a_charge_derate():
    battery = BatteryEngine(_cfg(initial_battery_soc_percent=60.0))
    battery.temperature_c = 2.0
    weather = _beam_weather(datetime(2025, 1, 5, 6, 0, tzinfo=TZ), 0.0)
    weather.temperature_c = -2.0
    fields = battery.apply(0.0, 1.0, weather)
    assert fields["battery_derate_reason"] != "low_temperature"
    fields = battery.apply(0.0, 0.0, weather)
    assert fields["battery_derate_reason"] == "low_temperature"


def test_idle_battery_self_discharges_slowly_and_stops_at_the_floor():
    config = _cfg(simulation_interval_seconds=3600, initial_battery_soc_percent=80.0)
    battery = BatteryEngine(config)
    weather = _beam_weather(datetime(2025, 3, 1, tzinfo=TZ), 0.0)
    for _ in range(30 * 24):
        battery.apply(0.0, 0.0, weather)
    assert 77.5 <= battery.soc_percent <= 78.5
    battery.soc_percent = config.battery_minimum_soc_percent
    battery.apply(0.0, 0.0, weather)
    assert battery.soc_percent == pytest.approx(config.battery_minimum_soc_percent)


@pytest.mark.asyncio
async def test_hybrid_inverter_standby_draw_only_while_pv_is_off():
    gen = TelemetryGenerator(_cfg())
    rows = await _rows(gen, datetime(2025, 3, 10, tzinfo=TZ), 24)
    night = [row for ts, row in rows if ts.hour < 5]
    noon = [row for ts, row in rows if 11 <= ts.hour < 13]
    assert all(row["load_breakdown_kw"].get("inverter_standby") == pytest.approx(0.04) for row in night)
    assert all("inverter_standby" not in row["load_breakdown_kw"] for row in noon)
    no_battery = TelemetryGenerator(_cfg(battery_present=False, system_type="On-grid"))
    row = (await no_battery.step(datetime(2025, 3, 10, 2, 0, tzinfo=TZ))).model_dump()
    assert "inverter_standby" not in row["load_breakdown_kw"]


@pytest.mark.asyncio
@pytest.mark.parametrize("kwp", [6.0, 7.5])
async def test_oversized_array_never_exceeds_the_inverter_rating(kwp):
    """DC:AC 1.2 (common in India) barely clips in the heat; 1.5 clips at midday."""
    gen = TelemetryGenerator(_cfg(solar_capacity_kwp=kwp, inverter_capacity_kw=5.0,
                                  simulation_interval_seconds=60, initial_soiling_loss_percent=0.0))
    rows = await _rows(gen, datetime(2025, 3, 3, 11, 0, tzinfo=TZ), 3)
    peak = max(row["solar_potential_kw"] for _, row in rows)
    assert peak <= 5.0
    clipped = [row for _, row in rows if row["inverter_status"] == "clipping"]
    if kwp >= 7.5:
        assert clipped and all(row["solar_clipped_kw"] > 0 for row in clipped)
    else:
        assert peak > 4.0
        assert all(row["solar_potential_kw"] == pytest.approx(5.0, abs=0.01) for row in clipped)


# ---- scenario / meter consistency -------------------------------------------------------------------


def test_ev_heavy_days_need_an_ev_charger():
    day = date(2025, 3, 3)
    assert _auto_weights(day, 18.6, True, has_ev_charger=False)["ev_heavy"] == 0.0
    assert _auto_weights(day, 18.6, True, has_ev_charger=True)["ev_heavy"] > 0.0
    assert not _cfg().has_ev_charger
    ev = '[{"device_id": "ev", "device_name": "EV", "device_type": "ev_charger", "rated_power_kw": 3.3}]'
    assert _cfg(device_catalog_json=ev).has_ev_charger


@pytest.mark.asyncio
async def test_no_export_meter_never_exports():
    gen = TelemetryGenerator(_cfg(meter_type="No export", initial_battery_soc_percent=100.0))
    assert gen.config.export_blocked
    rows = await _rows(gen, datetime(2025, 3, 3, 10, 0, tzinfo=TZ), 4)
    assert all(row["grid_export_power_kw"] == 0.0 for _, row in rows)
    assert any(row["solar_curtailed_kw"] > 0.1 for _, row in rows)
    assert rows[-1][1]["system"]["zero_export_mode"] is True
