"""
Run the alert rules (`domain/alerts.evaluate_home`) for one home: read its latest reading and stored state, save the new
state, save and deliver the alerts that start now.

Used by the alert worker every minute (`app/workers/alerts.py`) and by "Check now" (`POST /assistant/notifications/scan`).
Both share the stored state, so a manual check is exactly one extra evaluation step, never a second set of alerts.
"""
from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from datetime import datetime, timezone

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import EnergyNotFoundError
from app.modules.assistant.domain.alerts import (
    AlertDraft,
    AlertState,
    HomeAlertProfile,
    Observation,
    daily_summary_draft,
    evaluate_home,
)
from app.modules.assistant.notifications.deliver import save_notification
from app.modules.assistant.notifications.models import HomeAlertState, HomeNotification
from app.modules.energy.profile import build_simulator_profile
from app.modules.energy.schemas import LiveEnergyOut
from app.modules.energy.service import EnergyService
from app.modules.onboarding.enums import SystemType
from app.modules.onboarding.models import SolarSystem

Clock = Callable[[], datetime]

logger = logging.getLogger("volta.alerts")

DAILY_SUMMARY_KIND = "daily_energy_summary_ready"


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
        self,
        system: SolarSystem,
        user_id: uuid.UUID,
        *,
        extra: list[AlertDraft] | None = None,
        judge_gaps: bool = True,
    ) -> list[HomeNotification]:
        """
        One evaluation step for the home. `extra` drafts (the manual check's insight) are saved alongside.

        `judge_gaps=False` holds the missing-data rules (see `evaluate_home`); the worker passes it during its startup
        grace and while every home is silent.
        """
        now = self._clock()
        live = await self._live(system)
        profile = alert_profile(system, live)
        observation = observation_from_live(live)
        state = await load_state(self._db, system.household_id)
        drafts, state = evaluate_home(profile, observation, state, now, judge_gaps=judge_gaps)
        await store_state(self._db, system.household_id, state)
        drafts = await self._with_stored_daily_summary(drafts, system, profile, observation, now)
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

    async def _with_stored_daily_summary(
        self,
        drafts: list[AlertDraft],
        system: SolarSystem,
        profile: HomeAlertProfile,
        observation: Observation,
        now: datetime,
    ) -> list[AlertDraft]:
        """
        Replace the rules' daily-summary placeholder with one built from the day's stored ticks.

        The placeholder quotes the reading's "today" counters, which the producer keeps in memory: after a restart they
        start again at 0, so on 2026-12-24 every home was told "Solar made 0.0 kWh" at 22:46 although the day had seven
        hours of readings. The stored ticks survive restarts and carry their own coverage. When they cannot be read the
        summary is dropped rather than risk a wrong number.
        """
        if observation.reading_at is None or not any(d.kind == DAILY_SUMMARY_KIND for d in drafts):
            return drafts
        day = observation.reading_at.astimezone(profile.zone).date()
        try:
            summary = await self._energy.get_daily(
                system.household_id, day=day, system=system, now=now, empty_if_no_data=True
            )
        except Exception:  # noqa: BLE001 - a summary is optional; the alerts of this step must still be saved
            logger.exception("daily summary for %s could not be built from stored readings", system.household_id)
            summary = None
        replacement = (
            daily_summary_draft(
                solar_kwh=summary.solar_generation_kwh,
                home_kwh=summary.home_consumption_kwh,
                reading_count=summary.reading_count,
                covered_minutes=summary.covered_minutes,
                expected_minutes=summary.expected_minutes,
            )
            if summary is not None
            else None
        )
        if summary is not None and replacement is None:
            logger.info("daily summary for %s on %s skipped: too little stored data", system.household_id, day)
        kept = [d for d in drafts if d.kind != DAILY_SUMMARY_KIND]
        return [*kept, replacement] if replacement is not None else kept

    async def _live(self, system: SolarSystem) -> LiveEnergyOut | None:
        try:
            return await self._energy.get_live(system.household_id, system.location)
        except EnergyNotFoundError:
            return None
