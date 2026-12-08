"""
Insights over HTTP.

  GET /energy/me/forecast?hours=24    the next hours for the caller's home (or `?household_id=` for another home they own):
                                      hourly solar band, its day total, the battery plan and the best appliance times

The solar forecast is for every plan; the battery plan and appliance times come from the optimizer agent and follow its
plan-tier rule (`plan_status: not_in_plan` otherwise). Each section reports its own status and a plain note when it
could not be made, so one missing input never fails the page. An unknown or foreign home is a 404, never a 403.

Do not add `from __future__ import annotations` in this file: FastAPI resolves the annotations of dependencies.
"""
from fastapi import APIRouter, Depends, Query, Request

from app.agents_platform.agents.planning_data import GatewayPlanningData
from app.agents_platform.ambient.common import utcnow
from app.agents_platform.api.recommendations import optimizer_allowed
from app.agents_platform.insights.schemas import ForecastOut
from app.agents_platform.insights.service import DEFAULT_HOURS, MAX_HOURS, InsightsService
from app.ai.config import ai_settings
from app.core.deps import get_current_user
from app.core.rate_limit import limiter
from app.models.user import User
from app.modules.assistant.tools.gateway import EnergyDataGateway
from app.modules.energy.access import require_my_completed_system
from app.modules.energy.deps import get_energy_service
from app.modules.energy.service import EnergyService
from app.modules.onboarding.models import SolarSystem

router = APIRouter(prefix="/energy/me", tags=["insights"])


@router.get("/forecast", response_model=ForecastOut, summary="Solar forecast, battery plan and best times to run appliances")
@limiter.limit(ai_settings.RATE_LIMIT_ASSISTANT)
async def get_forecast(
    request: Request,
    hours: int = Query(default=DEFAULT_HOURS, ge=1, le=MAX_HOURS),
    user: User = Depends(get_current_user),
    system: SolarSystem = Depends(require_my_completed_system),
    energy: EnergyService = Depends(get_energy_service),
) -> ForecastOut:
    service = InsightsService(
        data=GatewayPlanningData(EnergyDataGateway(energy, system)), settings=ai_settings, clock=utcnow
    )
    return await service.forecast(system.household_id, hours=hours, optimizer_allowed=optimizer_allowed(user))
