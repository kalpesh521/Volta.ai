"""API shapes of the Insights forecast: the solar band, the battery plan and the best times to run appliances."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

SectionStatus = Literal["ok", "unavailable", "not_in_plan", "not_applicable"]


class ForecastPointOut(BaseModel):
    """One hour of the solar forecast, mean kW over the hour. `low`/`high` are the p10/p90 band."""

    hour: str  # local "HH:MM" of the hour's start
    start: datetime
    low: float
    likely: float
    high: float


class BatteryPointOut(BaseModel):
    """Planned state of charge at `at` (the first point is now, the rest are the end of each planned hour)."""

    hour: str  # local "HH:MM"
    at: datetime
    soc: float


class BatteryPlanOut(BaseModel):
    reserve_percent: float
    capacity_kwh: float
    points: list[BatteryPointOut]


class BestTimeOut(BaseModel):
    """
    When to run one controllable appliance, from the optimizer's placement. `saving_inr` is for ONE run at this time
    instead of the usual start; 0 when the usual start is already the cheapest, None when it could not be priced.
    """

    appliance: str
    window: str  # local "HH:MM-HH:MM", with " tomorrow" when it starts after midnight
    usual_start: str
    saving_inr: float | None
    unverified: bool  # priced on a tariff that is not an official tariff order
    basis: str


class ForecastOut(BaseModel):
    household_id: str
    generated_at: datetime
    timezone: str | None = None
    hours: int

    forecast_status: Literal["ok", "unavailable"]
    forecast_note: str | None = None
    points: list[ForecastPointOut] = Field(default_factory=list)
    expected_kwh: float | None = None  # exactly the sum of `points[].likely` (1 h each), rounded to 0.1
    expected_kwh_low: float | None = None
    expected_kwh_high: float | None = None
    confidence: Literal["high", "medium", "low"] | None = None

    plan_status: SectionStatus
    plan_note: str | None = None
    battery_plan: BatteryPlanOut | None = None  # only for a home with a battery
    best_times: list[BestTimeOut] = Field(default_factory=list)
