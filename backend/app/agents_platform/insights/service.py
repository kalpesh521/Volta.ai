"""
The Insights forecast for one home: the Forecast agent's hourly band, and the Optimizer agent's plan (battery curve and
best appliance times) when the home's plan tier includes the optimizer.

It runs the same agents, through the same data-scope port, as the assistant and the Recommender, so the Insights page,
the chat and the daily recommendations are computed the same way. Each section fails on its own: a home whose tariff is
unknown still gets its solar forecast, and a failure is a note on that section, never a failed page.
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from datetime import datetime

from app.agents_platform.agents.forecast.agent import NEEDS_LOCATION_REASON, ForecastAgent
from app.agents_platform.agents.optimizer.agent import OptimizerAgent, PlanUnavailable
from app.agents_platform.agents.optimizer.models import Status
from app.agents_platform.agents.planning_data import AuthorizedData, PlanningData
from app.agents_platform.ambient.recommender.signals import weather_factory
from app.agents_platform.contracts import AgentCall, AgentName, AgentStatus
from app.agents_platform.insights.build import battery_plan, best_times, day_total, forecast_points
from app.agents_platform.insights.schemas import ForecastOut
from app.ai.config import AISettings

logger = logging.getLogger("volta.insights")

DEFAULT_HOURS = 24
MAX_HOURS = 48

NO_FORECAST_NOTE = "Your home's location or recent readings are missing, so there is no solar forecast yet."
NOT_IN_PLAN_NOTE = "Battery and appliance planning is part of Volta Plus."
TRY_LATER_NOTE = "This could not be worked out right now. Please try again in a few minutes."
INFEASIBLE_NOTE = "No schedule fits your battery and grid limits for the next day."


class InsightsService:
    def __init__(self, *, data: PlanningData, settings: AISettings, clock: Callable[[], datetime]) -> None:
        self._data = data
        self._settings = settings
        self._clock = clock
        self._weather = weather_factory(settings)

    def _agent(self, cls, name: AgentName):
        return cls(
            AuthorizedData(name, self._data),
            now=self._clock,
            stale_threshold_seconds=self._settings.AI_STALE_DATA_SECONDS,
            weather=self._weather,
        )

    async def forecast(self, household_id: str, *, hours: int = DEFAULT_HOURS, optimizer_allowed: bool) -> ForecastOut:
        hours = max(1, min(MAX_HOURS, hours))
        out = ForecastOut(
            household_id=household_id,
            generated_at=self._clock(),
            hours=hours,
            forecast_status="unavailable",
            plan_status="not_in_plan" if not optimizer_allowed else "unavailable",
            plan_note=NOT_IN_PLAN_NOTE if not optimizer_allowed else None,
        )
        forecast_task = self._forecast(out, hours)
        if optimizer_allowed:
            await asyncio.gather(forecast_task, self._plan(out))
        else:
            await forecast_task
        return out

    async def _forecast(self, out: ForecastOut, hours: int) -> None:
        agent = self._agent(ForecastAgent, AgentName.FORECAST)
        call = AgentCall(
            agent=AgentName.FORECAST,
            question=f"Solar forecast for the next {hours} hours",
            intents=(AgentName.FORECAST.value,),
            deadline_seconds=self._settings.AI_FORECAST_AGENT_DEADLINE_SECONDS,
        )
        try:
            result = await asyncio.wait_for(agent.run(call), timeout=self._settings.AI_FORECAST_AGENT_DEADLINE_SECONDS)
        except Exception as exc:  # noqa: BLE001 - one section failing must not cost the page the other
            logger.warning("insights forecast failed: %s", type(exc).__name__)
            out.forecast_note = TRY_LATER_NOTE
            return
        if result.status is not AgentStatus.OK:
            out.forecast_note = NO_FORECAST_NOTE if result.fallback_reason == NEEDS_LOCATION_REASON else TRY_LATER_NOTE
            return
        facts = dict(result.facts.get(AgentName.FORECAST.value) or {})
        points = forecast_points(facts, hours)
        out.forecast_status = "ok" if points else "unavailable"
        out.forecast_note = None if points else NO_FORECAST_NOTE
        out.timezone = facts.get("timezone")
        out.points = points
        out.expected_kwh = day_total(points, "likely")
        out.expected_kwh_low = day_total(points, "low")
        out.expected_kwh_high = day_total(points, "high")
        out.confidence = (facts.get("confidence") or {}).get("level")

    async def _plan(self, out: ForecastOut) -> None:
        agent = self._agent(OptimizerAgent, AgentName.OPTIMIZER)
        call = AgentCall(
            agent=AgentName.OPTIMIZER,
            question="Battery and appliance plan for the next 24 hours",
            intents=(AgentName.OPTIMIZER.value,),
            deadline_seconds=self._settings.AI_OPTIMIZER_AGENT_DEADLINE_SECONDS,
        )
        try:
            planned = await asyncio.wait_for(agent.plan(call), timeout=self._settings.AI_OPTIMIZER_AGENT_DEADLINE_SECONDS)
        except Exception as exc:  # noqa: BLE001 - the plan failing must not cost the home its forecast
            logger.warning("insights plan failed: %s", type(exc).__name__)
            out.plan_note = TRY_LATER_NOTE
            return
        if isinstance(planned, PlanUnavailable):
            out.plan_note = planned.why
            return
        if planned.result.status is Status.INFEASIBLE:
            out.plan_note = INFEASIBLE_NOTE
            return
        out.plan_status = "ok"
        out.battery_plan = battery_plan(planned.result, planned.battery) if planned.battery is not None else None
        out.best_times = best_times(planned.result, unverified=not planned.table.verified)
