"""
Bill & tariff engine: versioned tariff tables, an itemised bill calculator and a what-if simulator.

The model never does arithmetic: every figure an answer may quote is a field (or a `to_facts()` entry).
The shipped tables are ILLUSTRATIVE and marked `verified=false`; every output carries that flag.

Entry points for the rest of the app (one engine, so every rupee figure agrees):
  * `bill_for_period(usage, table)`                       an itemised bill (calculator.py)
  * `home.table_from_home(home_tariff_from_row(grid))`    a home's own tariff from its grid config (home.py)
  * `savings.daily_solar_savings(day, table)`             what solar saved on a day (savings.py)
  * `investment.run_what_if(table, profile, request)`     upgrade what-if with 25-year cash flow (investment.py)
"""
from app.agents_platform.agents.bill_tariff.calculator import UNVERIFIED_WARNING, bill_for_period, calculate_bill
from app.agents_platform.agents.bill_tariff.models import (
    BillBreakdown,
    BillLine,
    ExportRules,
    MonthlyUsage,
    Slab,
    TariffTable,
    TodBand,
)
from app.agents_platform.agents.bill_tariff.tables import (
    TariffLoadError,
    TariffNotFound,
    TariffRegistry,
    TariffSelection,
    default_registry,
    flat_table,
    load_tariff_file,
    table_for,
)
from app.agents_platform.agents.bill_tariff.whatif import (
    AddBattery,
    AddSolar,
    ChangeTariff,
    ReduceConsumption,
    Scenario,
    ScenarioError,
    ScenarioResult,
    ShiftLoad,
    SimulationResult,
    simulate,
)

__all__ = [
    "UNVERIFIED_WARNING", "bill_for_period", "calculate_bill", "BillBreakdown", "BillLine", "ExportRules", "MonthlyUsage", "Slab",
    "TariffTable", "TodBand", "TariffLoadError", "TariffNotFound", "TariffRegistry", "TariffSelection",
    "default_registry", "flat_table", "load_tariff_file", "table_for", "AddBattery", "AddSolar", "ChangeTariff",
    "ReduceConsumption", "Scenario", "ScenarioError", "ScenarioResult", "ShiftLoad", "SimulationResult", "simulate",
]
