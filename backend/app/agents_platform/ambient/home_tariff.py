"""
The home's own tariff settings for the ambient workers, so a report or a recommendation prices on the same table as
Overview and the Bills page (`bill_tariff.home.home_tariff_from_row`), never on a flat rupee rate.

The planning-data port the agents read does not carry the grid-config row, so the workers read it here, from the same
row and with the same gate (`energy.insights.tariff_from_system`: off-grid, or no rate saved, means no tariff).
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents_platform.agents.bill_tariff.home import HomeTariff, home_tariff_from_row
from app.agents_platform.ambient.common import HouseholdTarget
from app.modules.energy.insights import tariff_from_system
from app.modules.energy.schemas import SimulatorProfileOut
from app.modules.onboarding.enums import MeterType
from app.modules.onboarding.repository import OnboardingRepository

HomeTariffLoader = Callable[[AsyncSession, HouseholdTarget], Awaitable[HomeTariff | None]]


async def load_home_tariff(db: AsyncSession, target: HouseholdTarget) -> HomeTariff | None:
    """The home's saved tariff, or None (no system, another user's system, off-grid, or no rate saved)."""
    system = await OnboardingRepository(db).get_system_by_household(target.household_id)
    if system is None or system.user_id != target.user_id or not tariff_from_system(system).applicable:
        return None
    return home_tariff_from_row(system.grid_config)


def profile_meter_type(profile: SimulatorProfileOut) -> str | None:
    """The meter type the profile implies (a zero-export home settles nothing, whatever its meter is called)."""
    return MeterType.NO_EXPORT.value if profile.zero_export_mode else profile.meter_type
