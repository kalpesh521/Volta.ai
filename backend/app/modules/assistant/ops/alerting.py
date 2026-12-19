"""
Run the alert rules (`domain/alerts.evaluate_home`) for one home: read its latest reading and stored state, save the new
state, save and deliver the alerts that start now.

Used by the alert worker every minute (`app/workers/alerts.py`) and by "Check now" (`POST /assistant/notifications/scan`).
Both share the stored state, so a manual check is exactly one extra evaluation step, never a second set of alerts.
"""
from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import datetime, timezone

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import EnergyNotFoundError
from app.modules.assistant.domain.alerts import AlertDraft, AlertState, HomeAlertProfile, Observation, evaluate_home
from app.modules.assistant.notifications.deliver import save_notification
from app.modules.assistant.notifications.models import HomeAlertState, HomeNotification
from app.modules.energy.profile import build_simulator_profile
from app.modules.energy.schemas import LiveEnergyOut
from app.modules.energy.service import EnergyService
from app.modules.onboarding.enums import SystemType
from app.modules.onboarding.models import SolarSystem

Clock = Callable[[], datetime]


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def reserve_percent(system: SolarSystem) -> float:
    """The battery reserve every screen and alert uses: the energy profile's `battery_minimum_soc_percent`."""
    return float(build_simulator_profile(system).battery_minimum_soc_percent)


def alert_profile(system: SolarSystem, live: LiveEnergyOut | None) -> HomeAlertProfile:
    profile = build_simulator_profile(system)
    grid = system.__dict__.get("grid_config")
    location = live.location if live is not None else None
    return HomeAlertProfile(
        battery_present=profile.battery_present,
        reserve_percent=profile.battery_minimum_soc_percent,
        grid_connected=system.system_type != SystemType.OFF_GRID.value,
        solar_kwp=profile.solar_capacity_kwp,
        inverter_kw=profile.inverter_capacity_kw or None,
        sanctioned_load_kw=float(grid.sanctioned_load_kw) if grid is not None and grid.sanctioned_load_kw else None,
        latitude=location.latitude if location is not None else None,
        longitude=location.longitude if location is not None else None,
        timezone=(location.timezone if location is not None and location.timezone else None) or "Asia/Kolkata",
    )


def observation_from_live(live: LiveEnergyOut | None) -> Observation:
    if live is None:
        return Observation(reading_at=None)
    weather = live.weather
    return Observation(
        reading_at=live.timestamp,
        data_source=live.data_source,
        data_quality=live.data_quality,
        grid_status=live.grid.status,
        soc_percent=live.battery.soc_percent if live.battery is not None else None,
        import_kw=live.grid.import_power_kw,
        voltage_v=live.grid.voltage_v,
        frequency_hz=live.grid.frequency_hz,
        solar_kw=live.solar.power_kw,
        curtailed_kw=float(live.flows.solar_curtailed_kw or 0.0),
        radiation_wm2=weather.shortwave_radiation_wm2 if weather is not None else None,
        fault_code=live.battery.fault_code if live.battery is not None else None,
        solar_today_kwh=live.solar.energy_today_kwh,
        home_today_kwh=live.load.consumption_today_kwh,
    )


async def load_state(db: AsyncSession, household_id: str) -> AlertState:
    row = await db.get(HomeAlertState, household_id, with_for_update=True)
    return AlertState() if row is None else AlertState.model_validate(row.state or {})


async def store_state(db: AsyncSession, household_id: str, state: AlertState) -> None:
    payload = state.model_dump(mode="json")
    row = await db.get(HomeAlertState, household_id)
    if row is not None:
        row.state = payload
        await db.flush()
        return
    try:
        async with db.begin_nested():
            db.add(HomeAlertState(household_id=household_id, state=payload))
            await db.flush()
    except IntegrityError:  # another evaluator created it a moment ago: overwrite with ours (latest step wins)
        row = await db.get(HomeAlertState, household_id, populate_existing=True)
        if row is not None:
            row.state = payload
            await db.flush()


class AlertEvaluator:
    def __init__(self, db: AsyncSession, energy: EnergyService, *, clock: Clock = _utcnow) -> None:
        self._db = db
        self._energy = energy
        self._clock = clock

    async def run(
        self, system: SolarSystem, user_id: uuid.UUID, *, extra: list[AlertDraft] | None = None
    ) -> list[HomeNotification]:
        """One evaluation step for the home. `extra` drafts (the manual check's insight) are saved alongside."""
        now = self._clock()
        live = await self._live(system)
        profile = alert_profile(system, live)
        state = await load_state(self._db, system.household_id)
        drafts, state = evaluate_home(profile, observation_from_live(live), state, now)
        await store_state(self._db, system.household_id, state)
        created: list[HomeNotification] = []
        for draft in [*drafts, *(extra or [])]:
            row = await save_notification(
                self._db,
                user_id=user_id,
                household_id=system.household_id,
                kind=draft.kind,
                title=draft.title,
                body=draft.body,
                dedupe=draft.dedupe,
                zone=profile.zone,
                now=now,
            )
            if row is not None:
                created.append(row)
        return created

    async def _live(self, system: SolarSystem) -> LiveEnergyOut | None:
        try:
            return await self._energy.get_live(system.household_id, system.location)
        except EnergyNotFoundError:
            return None
