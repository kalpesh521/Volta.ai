"""
Attribute measured power to energy flows (solar → home, battery → home, …).

The simulator *decides* dispatch from battery limits (`simulator/engines/energy_balance.py`). A real inverter has
already decided: we only see the measured totals and must say where the power went. The priority is the
same one the simulator uses, so flows from real and simulated homes mean the same thing:

    1. solar → home   2. solar → battery   3. solar → grid
    4. battery → home 5. grid → home       6. grid → battery

Whatever is left (measurement noise, a battery that also exports) is not invented: it stays unattributed and
the AC-bus check in the ingest worker reports the mismatch.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class Flows:
    solar_to_home_kw: float
    solar_to_battery_kw: float
    solar_to_grid_kw: float
    battery_to_home_kw: float
    grid_to_home_kw: float
    grid_to_battery_kw: float
    unserved_load_kw: float
    solar_curtailed_kw: float = 0.0

    def as_dict(self) -> dict[str, float]:
        return {key: round(value, 4) for key, value in asdict(self).items()}


def attribute_flows(
    *,
    solar_kw: float,
    load_kw: float,
    battery_charge_kw: float,
    battery_discharge_kw: float,
    grid_import_kw: float,
    grid_export_kw: float,
) -> Flows:
    solar = max(0.0, solar_kw)
    load = max(0.0, load_kw)
    charge = max(0.0, battery_charge_kw)
    discharge = max(0.0, battery_discharge_kw)
    grid_in = max(0.0, grid_import_kw)
    grid_out = max(0.0, grid_export_kw)

    solar_to_home = min(solar, load)
    solar_left = solar - solar_to_home
    load_left = load - solar_to_home

    solar_to_battery = min(solar_left, charge)
    solar_left -= solar_to_battery
    charge_left = charge - solar_to_battery

    solar_to_grid = min(solar_left, grid_out)

    battery_to_home = min(discharge, load_left)
    load_left -= battery_to_home

    grid_to_home = min(grid_in, load_left)
    load_left -= grid_to_home
    grid_left = grid_in - grid_to_home

    grid_to_battery = min(grid_left, charge_left)

    return Flows(
        solar_to_home_kw=solar_to_home,
        solar_to_battery_kw=solar_to_battery,
        solar_to_grid_kw=solar_to_grid,
        battery_to_home_kw=battery_to_home,
        grid_to_home_kw=grid_to_home,
        grid_to_battery_kw=grid_to_battery,
        # A measured load that no measured source covers. Real meters disagree by a few watts, so this is
        # only "unserved" when it is material; the ingest balance check reports the gap either way.
        unserved_load_kw=load_left if load_left > 0.05 else 0.0,
    )
