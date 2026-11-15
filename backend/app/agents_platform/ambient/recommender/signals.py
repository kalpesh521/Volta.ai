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
from datetime import datetime, timedelta
from functools import lru_cache
from typing import Any

from app.agents_platform.agents.forecast.agent import ForecastAgent, WeatherFactory
from app.agents_platform.agents.forecast.weather import OpenMeteoWeather
from app.agents_platform.agents.optimizer.agent import OptimizerAgent
from app.agents_platform.agents.planning_data import AuthorizedData, PlanningData
from app.agents_platform.ambient.common import local_day
from app.agents_platform.ambient.history import DailySource, load_days
from app.agents_platform.ambient.recommender.engine import summarise_history
from app.agents_platform.ambient.recommender.models import HistorySummary
from app.agents_platform.contracts import AgentCall, AgentName, AgentResult, AgentStatus
from app.ai.config import AISettings

logger = logging.getLogger("volta.ambient.recommender")

HISTORY_DAYS = 7  # the last seven completed local days


@lru_cache
def _open_meteo(timeout_seconds: float) -> OpenMeteoWeather:
    return OpenMeteoWeather(timeout_seconds=timeout_seconds)


def weather_factory(settings: AISettings) -> WeatherFactory:
    if not settings.AI_FORECAST_WEATHER_ENABLED:
        return lambda: None
    return lambda: _open_meteo(settings.AI_FORECAST_WEATHER_TIMEOUT_SECONDS)


@dataclass(frozen=True)
class Signals:
    forecast: dict[str, Any] | None
    optimizer: dict[str, Any] | None
    history: HistorySummary | None
    notes: tuple[str, ...] = field(default_factory=tuple)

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
    return Signals(forecast, optimizer, summarise_history(history_days), tuple(notes))
