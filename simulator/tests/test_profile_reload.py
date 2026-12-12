"""Live profile refresh: new homes start, edited homes rebuild, removed homes stop."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from simulator import main as sim_main
from simulator.config import SimulatorConfig
from simulator.dashboard import location_state
from simulator.profile import apply_onboarding_profile, profile_fingerprint
from simulator.telemetry_generator import TelemetryGenerator

TZ = ZoneInfo("Asia/Kolkata")
NOON = datetime(2026, 4, 4, 12, 0, tzinfo=TZ)


def _base(tmp_path, **overrides) -> SimulatorConfig:
    values = dict(
        weather_mode="fallback",
        timezone="Asia/Kolkata",
        latitude=18.6298,
        longitude=73.7997,
        random_seed=42,
        simulation_interval_seconds=60,
        scenario="normal_day",
        geocode_on_start=False,
        from_onboarding=True,
        rabbitmq_url="",
        ingest_url="",
        output_file=str(tmp_path / "telemetry.jsonl"),
        state_dir=str(tmp_path / "state"),
    )
    values.update(overrides)
    return SimulatorConfig(**values)


def _profile(household_id: str = "h1", **overrides) -> dict:
    profile = {
        "household_id": household_id,
        "system_type": "Hybrid",
        "panel_type": "Mono PERC",
        "panel_qty": 10,
        "solar_capacity_kwp": 5.0,
        "inverter_capacity_kw": 5.0,
        "battery_present": True,
        "battery_capacity_kwh": 10.0,
        "battery_usable_capacity_kwh": 9.5,
        "battery_minimum_soc_percent": 20.0,
        "battery_max_charge_power_kw": 3.0,
        "battery_max_discharge_power_kw": 3.0,
        "grid_available": True,
        "zero_export_mode": False,
        "primary_goal": "maximize_self_consumption",
        "tariff_type": "flat",
        "tariff_rate": 8.0,
        "devices": [],
        "text": "",
    }
    profile.update(overrides)
    return profile


def _no_battery(**overrides) -> dict:
    return _profile(
        battery_present=False,
        battery_capacity_kwh=0.0,
        battery_usable_capacity_kwh=0.0,
        battery_max_charge_power_kw=0.0,
        battery_max_discharge_power_kw=0.0,
        **overrides,
    )


@pytest.fixture
def api(monkeypatch):
    """Replace the HTTP fetch with a list the test controls (None = API down)."""
    state: dict = {"profiles": [], "calls": 0}

    async def fake_fetch(config, *, household_from_cli):
        state["calls"] += 1
        profiles = state["profiles"]
        if profiles is None:
            return None, "", RuntimeError("down")
        return [dict(item) for item in profiles], "http://api", None

    monkeypatch.setattr(sim_main, "fetch_onboarding_profiles", fake_fetch)
    sim_main._refresh_warned.clear()
    yield state
    location_state.active_generator = None


async def _running(base: SimulatorConfig, *profiles: dict) -> list[TelemetryGenerator]:
    generators = []
    for profile in profiles:
        generator = TelemetryGenerator(apply_onboarding_profile(base, profile))
        await generator.warmup(NOON)
        generators.append(generator)
    generators[0].open_output()
    return generators


async def _advance(generators, start: datetime, ticks: int) -> datetime:
    ts = start
    for _ in range(ticks):
        for generator in generators:
            await generator.step(ts)
        ts += timedelta(minutes=1)
    return ts


async def _refresh(base, generators, ts, *, persist=False):
    await sim_main.refresh_homes(
        base, generators, household_from_cli=False, sim_ts=ts, persist=persist
    )


def test_fingerprint_is_stable_and_changes_on_any_edit():
    a = _profile()
    b = dict(reversed(list(a.items())))
    assert profile_fingerprint(a) == profile_fingerprint(b)
    assert profile_fingerprint(a) != profile_fingerprint(_profile(solar_capacity_kwp=6.0))
    assert profile_fingerprint(a) != profile_fingerprint(
        _profile(devices=[{"device_id": "ac", "device_type": "air_conditioner"}])
    )
    assert apply_onboarding_profile(SimulatorConfig(), a).profile_fingerprint == profile_fingerprint(a)


async def test_unchanged_profile_keeps_the_same_generator(tmp_path, api):
    base = _base(tmp_path)
    generators = await _running(base, _profile())
    first = generators[0]
    api["profiles"] = [_profile()]
    await _refresh(base, generators, NOON)
    assert generators == [first]


async def test_edited_profile_rebuilds_generator_and_carries_state(tmp_path, api, caplog):
    base = _base(tmp_path)
    generators = await _running(base, _profile())
    old = generators[0]
    ts = await _advance(generators, NOON, 30)
    old.solar.days_since_cleaning = 9
    old.solar.soiling_loss = 0.07
    old.battery.soc_percent = 64.0
    before = old.state()
    assert before["solar"]["energy_total_kwh"] > 0

    api["profiles"] = [
        _profile(
            solar_capacity_kwp=7.5,
            inverter_capacity_kw=6.0,
            battery_capacity_kwh=5.0,
            battery_usable_capacity_kwh=4.75,
            tariff_rate=9.5,
            devices=[
                {
                    "device_id": "geyser_1",
                    "device_name": "Geyser",
                    "device_type": "water_heater",
                    "rated_power_kw": 2.0,
                }
            ],
        )
    ]
    with caplog.at_level(logging.INFO, logger="suryaa"):
        await _refresh(base, generators, ts)
        await _refresh(base, generators, ts)

    new = generators[0]
    assert new is not old
    assert new.config.solar_capacity_kwp == 7.5
    assert new.config.inverter_capacity_kw == 6.0
    assert new.config.battery_capacity_kwh == 5.0
    assert new.config.tariff_rate_inr_per_kwh == 9.5
    assert [d["device_id"] for d in new.config.device_catalog()] == ["geyser_1"]
    assert new.solar.energy_total_kwh == pytest.approx(before["solar"]["energy_total_kwh"])
    assert new.solar.energy_today_kwh == pytest.approx(before["solar"]["energy_today_kwh"])
    assert new.solar.days_since_cleaning == 9
    assert new.solar.soiling_loss == pytest.approx(0.07)
    assert new.load.consumption_total_kwh == pytest.approx(before["load"]["consumption_total_kwh"])
    assert new.grid.total_import_kwh == pytest.approx(before["grid"]["total_import_kwh"])
    assert new.battery.soc_percent == pytest.approx(64.0)
    assert new.battery.throughput_kwh == pytest.approx(before["battery"]["throughput_kwh"])
    assert new.config.household_seed == old.config.household_seed
    # The JSONL writer moves to the rebuilt generator.
    assert new.has_output and not old.has_output
    assert location_state.active_generator is not old
    reloads = [r for r in caplog.records if "Reloaded edited profile" in r.getMessage()]
    assert len(reloads) == 1

    record = await new.step(ts)
    assert record.solar_energy_total_kwh >= before["solar"]["energy_total_kwh"]
    assert record.home_consumption_total_kwh >= before["load"]["consumption_total_kwh"]


async def test_reload_with_same_physics_continues_the_same_timeline(tmp_path, api):
    """A rebuild must not reset counters or reseed randomness: output matches an untouched twin."""
    base = _base(tmp_path)
    twin = await _running(_base(tmp_path / "twin"), _profile())
    generators = await _running(base, _profile())
    ts = await _advance(twin + generators, NOON, 20)

    api["profiles"] = [_profile(text="renamed home")]
    await _refresh(base, generators, ts)
    assert generators[0].config.profile_fingerprint != twin[0].config.profile_fingerprint

    for _ in range(10):
        expected = (await twin[0].step(ts)).model_dump(mode="json", exclude={"wall_clock_time"})
        actual = (await generators[0].step(ts)).model_dump(mode="json", exclude={"wall_clock_time"})
        assert actual == expected
        ts += timedelta(minutes=1)


async def test_events_still_fire_across_a_reload(tmp_path, api):
    """The previous tick snapshot carries over, so a change at the rebuild is still reported."""
    base = _base(tmp_path)
    generators = await _running(base, _profile())
    ts = await _advance(generators, NOON, 2)
    generators[0]._prev = {**generators[0]._prev, "scenario": "heatwave"}
    api["profiles"] = [_profile(solar_capacity_kwp=6.0)]
    await _refresh(base, generators, ts)
    record = await generators[0].step(ts)
    kinds = [event["type"] for event in record.model_dump()["events"]]
    assert "scenario_changed" in kinds


@pytest.mark.parametrize(
    ("old_soc", "new_reserve", "expected"),
    [(15.0, 30.0, 30.0), (64.0, 30.0, 64.0), (100.0, 10.0, 100.0)],
)
async def test_soc_is_held_inside_the_new_reserve(tmp_path, api, old_soc, new_reserve, expected):
    base = _base(tmp_path)
    generators = await _running(base, _profile())
    generators[0].battery.soc_percent = old_soc
    api["profiles"] = [_profile(battery_minimum_soc_percent=new_reserve, battery_capacity_kwh=4.0)]
    await _refresh(base, generators, NOON)
    assert generators[0].battery.soc_percent == pytest.approx(expected)


async def test_battery_removed_then_added(tmp_path, api):
    base = _base(tmp_path)
    generators = await _running(base, _profile())
    generators[0].battery.soc_percent = 70.0

    api["profiles"] = [_no_battery()]
    await _refresh(base, generators, NOON)
    assert generators[0].config.battery_present is False
    assert generators[0].battery.soc_percent == 0.0

    api["profiles"] = [_profile()]
    await _refresh(base, generators, NOON)
    battery = generators[0].battery
    assert battery.soc_percent == pytest.approx(generators[0].config.initial_battery_soc_percent)
    assert battery.soh_percent == pytest.approx(generators[0].config.battery_soh_percent)
    assert battery.available


async def test_removed_home_is_stopped_and_state_saved(tmp_path, api, caplog):
    base = _base(tmp_path)
    generators = await _running(base, _profile("h1"), _profile("h2"))
    first = generators[0]
    location_state.active_generator = first

    api["profiles"] = [_profile("h2")]
    with caplog.at_level(logging.INFO, logger="suryaa"):
        await _refresh(base, generators, NOON, persist=True)
        await _refresh(base, generators, NOON, persist=True)

    assert [g.config.household_id for g in generators] == ["h2"]
    assert (tmp_path / "state" / "h1.json").exists()
    assert location_state.active_generator is generators[0]
    assert generators[0].has_output, "the JSONL writer moves to the next home"
    stops = [r for r in caplog.records if "Stopped generator for removed" in r.getMessage()]
    assert len(stops) == 1

    api["profiles"] = []
    await _refresh(base, generators, NOON)
    assert generators == []
    assert location_state.active_generator is None


async def test_api_down_changes_nothing(tmp_path, api):
    base = _base(tmp_path)
    generators = await _running(base, _profile("h1"))
    before = list(generators)
    api["profiles"] = None
    await _refresh(base, generators, NOON)
    assert generators == before


async def test_cli_home_without_profile_is_never_stopped(tmp_path, api):
    base = _base(tmp_path)
    cli_home = TelemetryGenerator(base)
    generators = [cli_home]
    api["profiles"] = [_profile("h9")]
    await _refresh(base, generators, NOON)
    assert [g.config.household_id for g in generators] == [base.household_id, "h9"]
    assert generators[0] is cli_home


async def test_new_home_is_started(tmp_path, api, caplog):
    base = _base(tmp_path)
    generators = await _running(base, _profile("h1"))
    api["profiles"] = [_profile("h1"), _profile("h2", solar_capacity_kwp=3.0)]
    with caplog.at_level(logging.INFO, logger="suryaa"):
        await _refresh(base, generators, NOON)
        await _refresh(base, generators, NOON)
    assert [g.config.household_id for g in generators] == ["h1", "h2"]
    assert generators[1].config.solar_capacity_kwp == 3.0
    starts = [r for r in caplog.records if "Started generator for new" in r.getMessage()]
    assert len(starts) == 1


async def test_invalid_profile_keeps_existing_home_and_warns_once(tmp_path, api, caplog):
    base = _base(tmp_path)
    generators = await _running(base, _profile("h1"))
    first = generators[0]
    broken = _profile("h1")
    del broken["solar_capacity_kwp"]
    api["profiles"] = [broken]
    with caplog.at_level(logging.WARNING, logger="suryaa"):
        await _refresh(base, generators, NOON)
        await _refresh(base, generators, NOON)
    assert generators == [first]
    warnings = [r for r in caplog.records if "invalid onboarding profile" in r.getMessage()]
    assert len(warnings) == 1


async def test_refresh_is_skipped_when_not_publishing(tmp_path, api):
    base = _base(tmp_path, from_onboarding=False)
    generators = [TelemetryGenerator(base)]
    api["profiles"] = [_profile("h2")]
    await _refresh(base, generators, NOON)
    assert api["calls"] == 0
    assert len(generators) == 1


def test_the_per_response_generated_at_stamp_does_not_count_as_an_edit():
    """The API stamps generated_at=now on every fetch; that alone must not rebuild the home every 15 s."""
    a = _profile()
    a["generated_at"] = "2026-12-08T10:00:00+00:00"
    b = dict(a, generated_at="2026-12-08T10:00:15+00:00")
    assert profile_fingerprint(a) == profile_fingerprint(b)
    assert profile_fingerprint(a) != profile_fingerprint(dict(b, solar_capacity_kwp=6.0))
