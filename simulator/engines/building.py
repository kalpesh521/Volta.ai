"""
Indoor temperature of the house: a first-order thermal mass.

A brick / RCC Indian home does not follow the outdoor air. Walls and the roof
slab store the day's heat, so rooms lag the outdoor swing by several hours:
an April night in Pune stays 28–30 °C indoors while it is 22 °C outside, and
a December afternoon indoors is cooler than the 29 °C peak outside.

    dT_in/dt = (T_eq − T_in) / τ
    T_eq     = T_out + internal gains + roof/wall solar gain (∝ GHI)

τ is `building_thermal_time_constant_hours` (4–8 h for masonry homes). The
update uses the real time since the previous tick, so any tick interval gives
the same curve.

`comfort_c` adds part of the outdoor humidity penalty (heat index − air
temperature): humid monsoon air feels warmer indoors too. Fans, the AC
thermostat and the fridge compressor read these values, not outdoor air.

The AC itself is not fed back into the house temperature: one room is cooled
and its compressor load already reflects holding that room at set-point.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from simulator.config import SimulatorConfig
from simulator.models import WeatherRecord

INTERNAL_GAIN_C = 0.8
SOLAR_GAIN_C_PER_KW_M2 = 2.0
# Daily-mean global irradiance (kW/m²) used for a steady-state start.
_MEAN_GHI_KW_M2 = 0.23
_HUMIDITY_SHARE = 0.5
_MAX_GAP_HOURS = 48.0


@dataclass(frozen=True)
class IndoorClimate:
    indoor_c: float
    comfort_c: float


def humidity_penalty_c(weather: WeatherRecord) -> float:
    """Indoor share of the outdoor heat-index excess (°C, small and bounded)."""
    feels = weather.apparent_temperature_c
    if feels is None:
        return 0.0
    return _HUMIDITY_SHARE * min(4.0, max(-1.0, feels - weather.temperature_c))


def equilibrium_indoor_c(weather: WeatherRecord) -> float:
    """Temperature the house would settle at if this weather held."""
    ghi_kw = max(0.0, weather.shortwave_radiation_wm2) / 1000.0
    return weather.temperature_c + INTERNAL_GAIN_C + SOLAR_GAIN_C_PER_KW_M2 * ghi_kw


def steady_indoor_c(weather: WeatherRecord) -> float:
    """Indoor temperature without history: today's mean outdoor air plus mean gains."""
    high, low = weather.temperature_max_today_c, weather.temperature_min_today_c
    base = 0.5 * (high + low) if high is not None and low is not None else weather.temperature_c
    return base + INTERNAL_GAIN_C + SOLAR_GAIN_C_PER_KW_M2 * _MEAN_GHI_KW_M2


def indoor_climate(indoor_c: float, weather: WeatherRecord) -> IndoorClimate:
    return IndoorClimate(indoor_c=round(indoor_c, 3), comfort_c=round(indoor_c + humidity_penalty_c(weather), 3))


class BuildingThermalModel:
    def __init__(self, config: SimulatorConfig) -> None:
        self.config = config
        self.indoor_c: float | None = None
        self._last: datetime | None = None

    def step(self, ts: datetime, weather: WeatherRecord) -> IndoorClimate:
        gap_h = (ts - self._last).total_seconds() / 3600.0 if self._last is not None else None
        if self.indoor_c is None or gap_h is None or gap_h < 0.0 or gap_h > _MAX_GAP_HOURS:
            self.indoor_c = steady_indoor_c(weather)
        elif gap_h > 0.0:
            tau_h = max(0.25, self.config.building_thermal_time_constant_hours)
            alpha = 1.0 - math.exp(-gap_h / tau_h)
            self.indoor_c += (equilibrium_indoor_c(weather) - self.indoor_c) * alpha
        self._last = ts
        return indoor_climate(self.indoor_c, weather)

    def current(self, weather: WeatherRecord) -> IndoorClimate:
        """Latest indoor state without advancing time (steady estimate before the first tick)."""
        indoor = self.indoor_c if self.indoor_c is not None else steady_indoor_c(weather)
        return indoor_climate(indoor, weather)

    def state(self) -> dict[str, Any]:
        return {
            "indoor_c": self.indoor_c,
            "last": self._last.isoformat() if self._last else None,
        }

    def restore(self, data: dict[str, Any]) -> None:
        indoor = data.get("indoor_c")
        last = data.get("last")
        self.indoor_c = float(indoor) if indoor is not None else None
        self._last = datetime.fromisoformat(last) if last else None
