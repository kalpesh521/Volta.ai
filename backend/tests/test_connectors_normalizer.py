"""Normalizer and flow attribution: partial vendor readings → canonical TelemetryRecord payloads."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.connectors.contracts import Capabilities, HomeFacts, PartialReading, split_signed
from app.connectors.flows import attribute_flows
from app.connectors.normalizer import CounterState, normalize
from app.modules.energy.schemas import TelemetryRecord

T0 = datetime(2026, 12, 19, 6, 0, tzinfo=timezone.utc)  # 11:30 IST


def facts(**overrides) -> HomeFacts:
    base = dict(household_id="home-1", provider="solaredge", timezone="Asia/Kolkata",
                has_battery=True, battery_usable_kwh=10.0)
    base.update(overrides)
    return HomeFacts(**base)


def reading(**overrides) -> PartialReading:
    base = dict(timestamp=T0, solar_power_kw=4.0, home_load_power_kw=1.5,
                grid_import_power_kw=0.0, grid_export_power_kw=1.0,
                battery_charge_power_kw=1.5, battery_discharge_power_kw=0.0, battery_soc_percent=60.0)
    base.update(overrides)
    return PartialReading(**base)


# --- split_signed -----------------------------------------------------------------------------------------

@pytest.mark.parametrize(
    "value, means, expected",
    [(2.0, "in", (2.0, 0.0)), (-2.0, "in", (0.0, 2.0)), (2.0, "out", (0.0, 2.0)),
     (-2.0, "out", (2.0, 0.0)), (None, "in", (None, None)), (0.0, "in", (0.0, 0.0))],
)
def test_split_signed(value, means, expected):
    assert split_signed(value, positive_means=means) == expected


# --- flows ------------------------------------------------------------------------------------------------

def test_flows_follow_priority():
    f = attribute_flows(solar_kw=4, load_kw=1.5, battery_charge_kw=1.5, battery_discharge_kw=0,
                        grid_import_kw=0, grid_export_kw=1)
    assert (f.solar_to_home_kw, f.solar_to_battery_kw, f.solar_to_grid_kw) == (1.5, 1.5, 1.0)
    assert f.grid_to_home_kw == f.battery_to_home_kw == f.unserved_load_kw == 0


def test_flows_night_battery_then_grid():
    f = attribute_flows(solar_kw=0, load_kw=2, battery_charge_kw=0, battery_discharge_kw=1.2,
                        grid_import_kw=0.8, grid_export_kw=0)
    assert f.battery_to_home_kw == 1.2 and f.grid_to_home_kw == pytest.approx(0.8)
    assert f.unserved_load_kw == 0


def test_flows_grid_charges_battery_after_home():
    f = attribute_flows(solar_kw=0, load_kw=1, battery_charge_kw=2, battery_discharge_kw=0,
                        grid_import_kw=3, grid_export_kw=0)
    assert f.grid_to_home_kw == 1 and f.grid_to_battery_kw == 2


def test_flows_material_gap_is_unserved_small_gap_is_noise():
    assert attribute_flows(solar_kw=0, load_kw=1, battery_charge_kw=0, battery_discharge_kw=0,
                           grid_import_kw=0.97, grid_export_kw=0).unserved_load_kw == 0
    assert attribute_flows(solar_kw=0, load_kw=1, battery_charge_kw=0, battery_discharge_kw=0,
                           grid_import_kw=0.5, grid_export_kw=0).unserved_load_kw == pytest.approx(0.5)


# --- normalize: required and derived fields ---------------------------------------------------------------

def test_full_reading_is_measured_and_valid_record():
    out = normalize(reading(battery_soh_percent=97.0, grid_voltage_v=231.0), facts())
    assert out.reason == "ok"
    record = TelemetryRecord.model_validate(out.payload)
    assert record.data_source == "solaredge"
    assert out.payload["data_quality"] == "measured"
    assert out.field_quality["home_load_power_kw"] == "measured"
    assert out.payload["battery_energy_available_kwh"] == 6.0
    assert out.payload["battery_status"] == "charging"


def test_missing_solar_is_skipped():
    out = normalize(reading(solar_power_kw=None), facts())
    assert out.payload is None and out.reason == "insufficient_fields:solar"


def test_missing_load_is_derived_from_balance():
    out = normalize(reading(home_load_power_kw=None), facts())
    assert out.payload["home_load_power_kw"] == pytest.approx(1.5)
    assert out.field_quality["home_load_power_kw"] == "derived"


def test_missing_grid_is_derived_from_balance():
    out = normalize(reading(grid_import_power_kw=None, grid_export_power_kw=None), facts())
    assert out.payload["grid_export_power_kw"] == pytest.approx(1.0)
    assert out.payload["grid_import_power_kw"] == 0.0
    assert out.field_quality["grid_export_power_kw"] == "derived"


def test_missing_grid_import_side_derived():
    out = normalize(reading(solar_power_kw=0, home_load_power_kw=2, battery_charge_power_kw=0,
                            grid_import_power_kw=None, grid_export_power_kw=None), facts())
    assert out.payload["grid_import_power_kw"] == pytest.approx(2.0)


def test_missing_battery_power_is_derived_from_balance():
    out = normalize(reading(battery_charge_power_kw=None, battery_discharge_power_kw=None), facts())
    assert out.payload["battery_charge_power_kw"] == pytest.approx(1.5)
    assert out.field_quality["battery_charge_power_kw"] == "derived"


def test_two_missing_groups_are_skipped_not_invented():
    out = normalize(reading(home_load_power_kw=None, grid_import_power_kw=None, grid_export_power_kw=None),
                    facts())
    assert out.payload is None and out.reason == "insufficient_fields:load,grid"


def test_one_sided_pair_fills_other_side_with_zero():
    out = normalize(reading(grid_import_power_kw=None, grid_export_power_kw=1.0), facts())
    assert out.payload["grid_import_power_kw"] == 0.0
    assert out.field_quality["grid_import_power_kw"] == "derived"
    assert out.field_quality["grid_export_power_kw"] == "measured"


def test_one_sided_idle_value_does_not_count_as_known():
    # export 0 says nothing about import: grid must be derived from the balance instead.
    out = normalize(reading(solar_power_kw=0, home_load_power_kw=2, battery_charge_power_kw=0,
                            grid_import_power_kw=None, grid_export_power_kw=0.0), facts())
    assert out.payload["grid_import_power_kw"] == pytest.approx(2.0)


def test_no_battery_home_gets_simulator_shape():
    out = normalize(reading(battery_charge_power_kw=None, battery_discharge_power_kw=None,
                            battery_soc_percent=None, grid_export_power_kw=2.5),
                    facts(has_battery=False))
    p = out.payload
    assert p["battery_status"] == "unavailable"
    assert p["battery_charge_power_kw"] == 0.0 and p["battery_soc_percent"] == 0.0
    TelemetryRecord.model_validate(p)


def test_unknown_battery_state_stays_none_not_zero():
    out = normalize(reading(battery_soc_percent=None), facts())
    p = out.payload
    assert p["battery_soc_percent"] is None
    assert p["battery_soh_percent"] is None
    assert p["battery_energy_available_kwh"] is None
    assert out.field_quality["battery_soc_percent"] == "missing"
    assert p["data_quality"] == "partial"
    record = TelemetryRecord.model_validate(p)
    assert record.battery_soc_percent is None


def test_full_battery_status():
    out = normalize(reading(battery_charge_power_kw=0, grid_export_power_kw=2.5, battery_soc_percent=100), facts())
    assert out.payload["battery_status"] == "full"


def test_grid_outage_reported():
    out = normalize(reading(grid_available=False, grid_export_power_kw=0, battery_charge_power_kw=2.5), facts())
    assert out.payload["grid_status"] == "outage"
    assert out.field_quality["grid_status"] == "measured"


def test_vendor_extra_kept_separately():
    out = normalize(reading(vendor_extra={"inverter_temp_c": 48.2, "solar_power_kw": "x"}), facts())
    assert out.payload["vendor_extra"] == {"inverter_temp_c": 48.2, "solar_power_kw": "x"}
    assert out.payload["solar_power_kw"] == 4.0


def test_negative_power_is_clamped():
    out = normalize(reading(solar_power_kw=-0.01, home_load_power_kw=None), facts())
    assert out.payload["solar_power_kw"] == 0.0


# --- normalize: energy accounting -------------------------------------------------------------------------

def test_first_sample_credits_no_energy():
    out = normalize(reading(), facts())
    assert out.payload["solar_energy_interval_kwh"] == 0
    assert out.payload["interval_seconds"] is None
    assert out.state.last_timestamp == T0


def test_power_times_elapsed_without_counters():
    first = normalize(reading(), facts())
    out = normalize(reading(timestamp=T0 + timedelta(minutes=15)), facts(), first.state)
    assert out.payload["solar_energy_interval_kwh"] == pytest.approx(1.0)  # 4 kW × 0.25 h
    assert out.payload["solar_energy_today_kwh"] == pytest.approx(1.0)
    assert out.payload["solar_energy_total_kwh"] == pytest.approx(1.0)
    assert out.field_quality["solar_energy_total_kwh"] == "derived"
    assert out.payload["interval_seconds"] == 900


def test_counters_diff_is_preferred_over_power():
    first = normalize(reading(solar_energy_total_kwh=1000.0), facts())
    out = normalize(reading(timestamp=T0 + timedelta(minutes=15), solar_energy_total_kwh=1000.8),
                    facts(), first.state)
    assert out.payload["solar_energy_interval_kwh"] == pytest.approx(0.8)
    assert out.payload["solar_energy_total_kwh"] == 1000.8
    assert out.field_quality["solar_energy_total_kwh"] == "measured"


def test_counter_reset_falls_back_to_power_never_negative():
    first = normalize(reading(solar_energy_total_kwh=1000.0), facts())
    out = normalize(reading(timestamp=T0 + timedelta(minutes=15), solar_energy_total_kwh=3.0),
                    facts(), first.state)
    assert out.payload["solar_energy_interval_kwh"] == pytest.approx(1.0)
    # The next interval diffs against the new counter base.
    nxt = normalize(reading(timestamp=T0 + timedelta(minutes=30), solar_energy_total_kwh=3.5),
                    facts(), out.state)
    assert nxt.payload["solar_energy_interval_kwh"] == pytest.approx(0.5)


def test_long_gap_credits_nothing():
    first = normalize(reading(), facts())
    out = normalize(reading(timestamp=T0 + timedelta(hours=3)), facts(), first.state)
    assert out.payload["solar_energy_interval_kwh"] == 0
    assert out.payload["interval_seconds"] is None


def test_duplicate_or_older_sample_is_skipped():
    first = normalize(reading(), facts())
    assert normalize(reading(), facts(), first.state).reason == "stale_or_duplicate"
    assert normalize(reading(timestamp=T0 - timedelta(minutes=1)), facts(), first.state).payload is None


def test_today_resets_at_local_midnight():
    late = datetime(2026, 12, 19, 18, 15, tzinfo=timezone.utc)  # 23:45 IST
    a = normalize(reading(timestamp=late), facts())
    b = normalize(reading(timestamp=late + timedelta(minutes=10)), facts(), a.state)  # 23:55 IST
    c = normalize(reading(timestamp=late + timedelta(minutes=20)), facts(), b.state)  # 00:05 IST next day
    assert b.payload["home_consumption_today_kwh"] > 0
    assert c.payload["home_consumption_today_kwh"] == pytest.approx(1.5 * 10 / 60)
    assert c.payload["home_consumption_total_kwh"] == pytest.approx(1.5 * 20 / 60)


def test_state_round_trips_through_json():
    first = normalize(reading(solar_energy_total_kwh=5.0), facts())
    restored = CounterState.model_validate_json(first.state.model_dump_json())
    out = normalize(reading(timestamp=T0 + timedelta(minutes=5), solar_energy_total_kwh=5.2), facts(), restored)
    assert out.payload["solar_energy_interval_kwh"] == pytest.approx(0.2)


def test_input_state_is_not_mutated():
    first = normalize(reading(), facts())
    snapshot = first.state.model_dump()
    normalize(reading(timestamp=T0 + timedelta(minutes=5)), facts(), first.state)
    assert first.state.model_dump() == snapshot


def test_capabilities_from_reading():
    caps = Capabilities.from_reading(PartialReading(timestamp=T0, solar_power_kw=1, grid_import_power_kw=0.2,
                                                    grid_export_power_kw=0, total_import_kwh=10))
    assert caps.solar and caps.grid and caps.lifetime_counters
    assert not caps.load and not caps.battery_power and not caps.battery_soc
