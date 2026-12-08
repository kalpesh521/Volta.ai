"""Unit tests for assistant-derived fields (priority, peak, savings)."""
from app.modules.energy.insights import (
    HouseholdTariff,
    derive_device_priority,
    estimated_savings_inr,
    flat_tariff,
    peak_load_kw,
)


def test_device_priority_ranking():
    assert derive_device_priority(critical=True, rated_power_kw=0.15) == "critical"
    assert derive_device_priority(critical=False, rated_power_kw=1.5) == "important"
    assert derive_device_priority(critical=False, rated_power_kw=0.6) == "flexible"
    assert derive_device_priority(critical=True, rated_power_kw=3.3) == "critical"


def test_peak_load_empty_and_max():
    assert peak_load_kw([]) == 0.0
    assert peak_load_kw([1.2, 2.4, 0.8]) == 2.4


def test_estimated_savings_is_bill_without_solar_minus_bill_with_solar():
    tariff = flat_tariff(rate=10.0, export_credit=4.0, meter_type="Net metering")
    # Load 2.5, import 0.5, export 1. Without solar: 2.5 x 10 = 25. With solar (net metering): the 1 kWh export
    # offsets the 0.5 import, the other 0.5 is banked and valued at the Rs 3 settlement rate: 0 - 1.5.
    assert estimated_savings_inr(
        solar_generation_kwh=3.0,
        grid_export_kwh=1.0,
        grid_import_kwh=0.5,
        home_consumption_kwh=2.5,
        tariff=tariff,
    ) == 26.5
    # Net billing: export paid at the Rs 4 export rate instead. Without 25; with 0.5 x 10 - 1 x 4 = 1.
    billing = flat_tariff(rate=10.0, export_credit=4.0, meter_type="Gross metering")
    assert estimated_savings_inr(
        solar_generation_kwh=3.0, grid_export_kwh=1.0, grid_import_kwh=0.5, home_consumption_kwh=2.5, tariff=billing,
    ) == 12.0  # gross metering: all 2.5 load still bought (cancels); all 3 kWh generated sold at Rs 4


def test_estimated_savings_none_without_tariff():
    tariff = HouseholdTariff(None, None, None, None, False)
    assert (
        estimated_savings_inr(
            solar_generation_kwh=5.0,
            grid_export_kwh=1.0,
            tariff=tariff,
        )
        is None
    )
