"""
Gathers what the Recommender engine reads: the Forecast and Optimizer agents' facts, and recent history.

It reuses the agents exactly as the chat does (same engines, same data scopes, same honesty about missing inputs), so a
recommendation can never contradict what the assistant would answer to "what should I do tomorrow?". Each source
fails on its own: a home with no location has no forecast, but may still get a history-based tip.
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal
from functools import lru_cache
from typing import Any

from app.agents_platform.agents.bill_tariff.home import HomeTariff, select_home_table
from app.agents_platform.agents.bill_tariff.tables import TariffNotFound
from app.agents_platform.agents.forecast.agent import ForecastAgent, WeatherFactory
from app.agents_platform.agents.forecast.weather import OpenMeteoWeather
from app.agents_platform.agents.optimizer.agent import OptimizerAgent
from app.agents_platform.agents.planning_data import AuthorizedData, PlanningData
from app.agents_platform.ambient.common import local_day
from app.agents_platform.ambient.history import DailySource, load_days
from app.agents_platform.ambient.home_tariff import profile_meter_type
from app.agents_platform.ambient.recommender.engine import summarise_history
from app.agents_platform.ambient.recommender.models import ExportSettlement, HistorySummary, HomeTraits
from app.agents_platform.contracts import AgentCall, AgentName, AgentResult, AgentStatus
from app.ai.config import AISettings
from app.modules.energy.schemas import SimulatorProfileOut
from app.modules.onboarding.enums import MeterType, TariffType

logger = logging.getLogger("volta.ambient.recommender")

HISTORY_DAYS = 7  # the last seven completed local days


@lru_cache
def _open_meteo(timeout_seconds: float) -> OpenMeteoWeather:
    return OpenMeteoWeather(timeout_seconds=timeout_seconds)


def weather_factory(settings: AISettings) -> WeatherFactory:
    if not settings.AI_FORECAST_WEATHER_ENABLED:
        return lambda: None
    return lambda: _open_meteo(settings.AI_FORECAST_WEATHER_TIMEOUT_SECONDS)


_METER_SETTLEMENT = {
    MeterType.NET_METERING.value: ExportSettlement.NET_METERING,
    MeterType.GROSS_METERING.value: ExportSettlement.GROSS,
    MeterType.NO_EXPORT.value: ExportSettlement.NO_EXPORT,
}


_MODE_SETTLEMENT = {
    "net_metering": ExportSettlement.NET_METERING,
    "net_billing": ExportSettlement.NET_BILLING,
    "gross_metering": ExportSettlement.GROSS,
    "no_export": ExportSettlement.NO_EXPORT,
}
CATEGORY = "residential"


def home_traits(
    profile: SimulatorProfileOut,
    *,
    home: HomeTariff | None = None,
    discom: str | None = None,
    sanctioned_load_kw: float | None = None,
    on_date: date | None = None,
) -> HomeTraits:
    """
    The home's battery, tariff shape and export settlement, and the table it is priced on (its own tariff settings when
    `home` is given, else the flagged fallback from the profile's rate), so rupee advice comes from the shared engine.
    """
    if profile.zero_export_mode:
        export = ExportSettlement.NO_EXPORT
    elif home is not None:
        export = _MODE_SETTLEMENT[home.effective_settlement]
    else:
        export = _METER_SETTLEMENT.get(profile.meter_type or "", ExportSettlement.UNKNOWN)
    table = None
    if profile.grid_available and (home is not None or profile.tariff_rate is not None):
        try:
            table = select_home_table(
                home, discom=discom, category=CATEGORY, on_date=on_date or date.today(),
                flat_rate=profile.tariff_rate, flat_export_credit=profile.export_credit_inr_per_kwh or 0,
                meter_type=profile_meter_type(profile),
            ).table
        except TariffNotFound:
            table = None
    tod = profile.tariff_type == TariffType.TIME_OF_USE.value or bool(
        table is not None and any(b.adjust_inr_per_kwh != 0 or b.multiplier != 1 for b in table.tod_bands)
    )
    load_kw = sanctioned_load_kw if sanctioned_load_kw is not None else (home.sanctioned_load_kw if home else None)
    return HomeTraits(
        battery_present=profile.battery_present,
        tod_tariff=tod,
        export=export,
        tariff=table,
        sanctioned_load_kw=None if load_kw is None else Decimal(str(load_kw)),
    )


@dataclass(frozen=True)
class Signals:
    forecast: dict[str, Any] | None
    optimizer: dict[str, Any] | None
    history: HistorySummary | None
    notes: tuple[str, ...] = field(default_factory=tuple)
    home: HomeTraits | None = None

    @property
    def has_data(self) -> bool:
        return self.forecast is not None or self.optimizer is not None or self.history is not None


async def _facts(agent: Any, name: AgentName, deadline: float, notes: list[str]) -> dict[str, Any] | None:
    call = AgentCall(agent=name, question="Daily recommendation", intents=(name.value,), deadline_seconds=deadline)
    try:
        result: AgentResult = await asyncio.wait_for(agent.run(call), timeout=deadline)
    except Exception as exc:  # noqa: BLE001 - one source failing must not cost the home its other recommendations
        notes.append(f"{name.value}_failed:{type(exc).__name__}")
        logger.warning("recommender source %s failed: %s", name.value, type(exc).__name__)
        return None
    if result.status is not AgentStatus.OK:
        notes.append(f"{name.value}_{result.fallback_reason or result.status.value}")
        return None
    return dict(result.facts.get(name.value) or {}) or None


async def collect_signals(
    *,
    data: PlanningData,
    daily: DailySource,
    now: datetime,
    settings: AISettings,
    zone,
    optimizer_allowed: bool,
    clock: Callable[[], datetime],
    home_tariff: HomeTariff | None = None,
) -> Signals:
    notes: list[str] = []
    weather = weather_factory(settings)
    forecast_agent = ForecastAgent(
        AuthorizedData(AgentName.FORECAST, data), now=clock, stale_threshold_seconds=settings.AI_STALE_DATA_SECONDS, weather=weather
    )
    optimizer_agent = OptimizerAgent(
        AuthorizedData(AgentName.OPTIMIZER, data), now=clock, stale_threshold_seconds=settings.AI_STALE_DATA_SECONDS, weather=weather
    )
    today = local_day(now, zone)
    days = [today - timedelta(days=n) for n in range(HISTORY_DAYS, 0, -1)]

    forecast_task = _facts(forecast_agent, AgentName.FORECAST, settings.AI_FORECAST_AGENT_DEADLINE_SECONDS, notes)
    history_task = load_days(daily, days)
    if optimizer_allowed:  # a free home never runs the optimizer: no compute spent, nothing to leak
        forecast, optimizer, history_days = await asyncio.gather(
            forecast_task, _facts(optimizer_agent, AgentName.OPTIMIZER, settings.AI_OPTIMIZER_AGENT_DEADLINE_SECONDS, notes), history_task
        )
    else:
        forecast, history_days = await asyncio.gather(forecast_task, history_task)
        optimizer = None
    onboarding = data.onboarding()
    traits = home_traits(
        data.profile(), home=home_tariff, discom=onboarding.discom, sanctioned_load_kw=onboarding.sanctioned_load_kw, on_date=today
    )
    return Signals(forecast, optimizer, summarise_history(history_days), tuple(notes), traits)
