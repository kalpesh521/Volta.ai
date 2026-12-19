"""Recommendations, in-app alerts, and user automation rules."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import EnergyNotFoundError
from app.modules.assistant.notifications.models import HomeNotification
from app.modules.assistant.ops.models import AutomationRule
from app.agents_platform.agents.device_action.service import ActionService
from app.modules.assistant.domain.alerts import UPDATE_KINDS, recommendation_draft
from app.modules.assistant.notifications.cache import notification_cache
from app.modules.assistant.notifications.deliver import save_notification
from app.modules.assistant.ops.alerting import AlertEvaluator
from app.modules.assistant.notifications.serialize import notification_out
from app.modules.assistant.domain.recommendations import (
    DeviceOption,
    HourPoint,
    detect_abnormal_consumption,
    detect_high_grid_import,
    estimate_backup_hours,
    find_best_device_schedule,
    identify_solar_surplus_window,
)
from app.modules.assistant.ops.schemas import (
    AutomationIn,
    AutomationOut,
    AutomationResult,
    NotificationOut,
    NotificationSummaryOut,
    RecommendationOut,
)
from app.modules.energy.profile import build_simulator_profile
from app.modules.energy.service import EnergyService
from app.modules.onboarding.models import SolarSystem


class HomeOpsService:
    def __init__(self, db: AsyncSession, energy: EnergyService, actions: ActionService) -> None:
        self._db = db
        self._energy = energy
        self._actions = actions

    async def recommendations(self, system: SolarSystem) -> RecommendationOut:
        live = await self._live(system)
        if live is None:
            return RecommendationOut()
        hourly = await self._hours(system.household_id)
        daily_savings = await self._savings(system.household_id)
        surplus = round(live.solar.power_kw - live.load.power_kw, 3)
        profile = build_simulator_profile(system)
        reserve = profile.battery_minimum_soc_percent
        # None SoC = the inverter does not report it: no backup estimate rather than one built on a guess.
        soc = live.battery.soc_percent if profile.battery_present and live.battery is not None else None
        usable = None
        if soc is not None:
            usable = profile.battery_capacity_kwh * max(0.0, soc - reserve) / 100.0
        devices = [
            DeviceOption(
                device=item.device_type,
                rated_power_kw=float(item.rated_power_kw),
                controllable=bool(item.controllable),
                critical=bool(item.critical),
                state=item.current_state,
            )
            for item in live.devices
        ]
        return RecommendationOut(
            surplus_kw=surplus,
            backup_hours=estimate_backup_hours(usable_kwh=usable, load_kw=live.load.power_kw),
            estimated_savings_inr=daily_savings,
            surplus_window=identify_solar_surplus_window(hourly),
            high_grid_import=detect_high_grid_import(live.grid.import_power_kw),
            abnormal_consumption=detect_abnormal_consumption([point.home_kwh for point in hourly]),
            best_device=find_best_device_schedule(
                devices, surplus_kw=surplus, soc_percent=soc, reserve_percent=reserve
            ),
        )

    async def scan_alerts(self, system: SolarSystem, user_id: uuid.UUID) -> list[NotificationOut]:
        """
        "Check now": one evaluation step of the same rules the alert worker runs every minute (shared state, so never a
        duplicate), plus today's energy insight as an update.
        """
        advice = await self.recommendations(system)
        insight = recommendation_draft(_insight_text(advice))
        rows = await AlertEvaluator(self._db, self._energy).run(system, user_id, extra=[insight] if insight else None)
        return [notification_out(row) for row in rows]

    async def list_notifications(
        self,
        system: SolarSystem,
        user_id: uuid.UUID,
        *,
        limit: int = 50,
        before: datetime | None = None,
        category: str | None = None,
    ) -> list[NotificationOut]:
        """Newest first. `before` (a created_at from the previous page) pages back; `category` is "alert" or "update"."""
        default_page = limit == 50 and before is None and category is None
        if default_page:
            cached = await notification_cache.get_list(str(user_id), system.household_id)
            if cached is not None:
                return [NotificationOut.model_validate(item) for item in cached]
        query = select(HomeNotification).where(
            HomeNotification.user_id == user_id, HomeNotification.household_id == system.household_id
        )
        if before is not None:
            query = query.where(HomeNotification.created_at < before)
        if category == "update":
            query = query.where(HomeNotification.kind.in_(sorted(UPDATE_KINDS)))
        elif category == "alert":
            query = query.where(HomeNotification.kind.not_in(sorted(UPDATE_KINDS)))
        result = await self._db.execute(query.order_by(HomeNotification.created_at.desc()).limit(limit))
        rows = [notification_out(row) for row in result.scalars()]
        if default_page:
            await notification_cache.set_list(
                str(user_id),
                system.household_id,
                [row.model_dump(mode="json") for row in rows],
            )
        return rows

    async def notification_summary(self, system: SolarSystem, user_id: uuid.UUID) -> NotificationSummaryOut:
        is_update = HomeNotification.kind.in_(sorted(UPDATE_KINDS))
        result = await self._db.execute(
            select(is_update, func.count())
            .where(
                HomeNotification.user_id == user_id,
                HomeNotification.household_id == system.household_id,
                HomeNotification.read_at.is_(None),
            )
            .group_by(is_update)
        )
        counts = {bool(flag): int(total) for flag, total in result.all()}
        return NotificationSummaryOut(unread_alerts=counts.get(False, 0), unread_updates=counts.get(True, 0))

    async def mark_read(self, system: SolarSystem, user_id: uuid.UUID, notification_id: uuid.UUID) -> NotificationOut | None:
        result = await self._db.execute(
            select(HomeNotification).where(
                HomeNotification.id == notification_id,
                HomeNotification.user_id == user_id,
                HomeNotification.household_id == system.household_id,
            )
        )
        row = result.scalar_one_or_none()
        if row is None:
            return None
        row.read_at = datetime.now(timezone.utc)
        await self._db.flush()
        await notification_cache.invalidate(str(user_id), system.household_id)
        return notification_out(row)

    async def mark_all_read(self, system: SolarSystem, user_id: uuid.UUID, *, category: str | None = None) -> int:
        statement = update(HomeNotification).where(
            HomeNotification.user_id == user_id,
            HomeNotification.household_id == system.household_id,
            HomeNotification.read_at.is_(None),
        )
        if category == "update":
            statement = statement.where(HomeNotification.kind.in_(sorted(UPDATE_KINDS)))
        elif category == "alert":
            statement = statement.where(HomeNotification.kind.not_in(sorted(UPDATE_KINDS)))
        result = await self._db.execute(
            statement.values(read_at=datetime.now(timezone.utc)).execution_options(synchronize_session=False)
        )
        await self._db.flush()
        await notification_cache.invalidate(str(user_id), system.household_id)
        return int(result.rowcount or 0)

    async def create_rule(self, system: SolarSystem, user_id: uuid.UUID, payload: AutomationIn) -> AutomationOut:
        row = AutomationRule(
            user_id=user_id,
            household_id=system.household_id,
            name=payload.name.strip(),
            device=payload.device,
            command=payload.command,
            surplus_kw_min=payload.surplus_kw_min,
            soc_percent_min=payload.soc_percent_min,
            mode=payload.mode,
            enabled=payload.mode != "disabled",
        )
        self._db.add(row)
        await self._db.flush()
        return _rule_out(row)

    async def list_rules(self, system: SolarSystem, user_id: uuid.UUID) -> list[AutomationOut]:
        result = await self._db.execute(
            select(AutomationRule)
            .where(AutomationRule.user_id == user_id, AutomationRule.household_id == system.household_id)
            .order_by(AutomationRule.created_at.desc())
        )
        return [_rule_out(row) for row in result.scalars()]

    async def evaluate(self, system: SolarSystem, user_id: uuid.UUID) -> list[AutomationResult]:
        live = await self._live(system)
        surplus = None if live is None else round(live.solar.power_kw - live.load.power_kw, 3)
        soc = None if live is None or live.battery is None else live.battery.soc_percent
        rules = await self._db.execute(
            select(AutomationRule).where(
                AutomationRule.user_id == user_id,
                AutomationRule.household_id == system.household_id,
            )
        )
        results: list[AutomationResult] = []
        for rule in rules.scalars():
            matched = _matches(rule, surplus, soc)
            if not matched:
                results.append(AutomationResult(rule_id=rule.id, matched=False, mode=rule.mode))
                continue
            mode = rule.mode
            if mode == "automatic_for_approved_devices" and (
                not settings.DEVICE_CONTROL_ENABLED or settings.DEVICE_KILL_SWITCH
            ):
                mode = "require_confirmation"
            if mode == "suggest_only":
                note = await self._suggest(system, user_id, rule, surplus)
                results.append(
                    AutomationResult(rule_id=rule.id, matched=True, mode=mode, notification_id=note.id if note else None)
                )
                continue
            if mode in {"require_confirmation", "automatic_for_approved_devices"}:
                question = f"Turn {rule.command} the {rule.device.replace('_', ' ')}"
                proposal = await self._actions.propose(system, user_id, question)
                if mode == "automatic_for_approved_devices" and proposal.status == "awaiting_confirmation":
                    proposal = await self._actions.confirm(system, user_id, proposal.proposal_id, True)
                results.append(
                    AutomationResult(rule_id=rule.id, matched=True, mode=mode, proposal_id=proposal.proposal_id)
                )
                continue
            results.append(AutomationResult(rule_id=rule.id, matched=True, mode=mode))
        return results

    async def _suggest(self, system, user_id, rule: AutomationRule, surplus: float | None) -> HomeNotification | None:
        amount = f"{surplus:.1f} kW" if surplus is not None else "available solar"
        return await save_notification(
            self._db,
            user_id=user_id,
            household_id=system.household_id,
            kind="automation_suggestion",
            title=rule.name,
            body=f"Solar surplus is {amount}. {rule.command} the {rule.device.replace('_', ' ')}?",
            ref_id=str(rule.id),
        )

    async def _live(self, system: SolarSystem):
        try:
            return await self._energy.get_live(system.household_id, system.location)
        except EnergyNotFoundError:
            return None

    async def _hours(self, household_id: str) -> list[HourPoint]:
        try:
            summary = await self._energy.get_hourly(household_id)
        except EnergyNotFoundError:
            return []
        return [
            HourPoint(
                hour=bucket.hour_start.strftime("%H:%M"),
                solar_kwh=bucket.solar_generation_kwh,
                home_kwh=bucket.home_consumption_kwh,
                import_kwh=bucket.grid_import_kwh,
            )
            for bucket in summary.buckets
        ]

    async def _savings(self, household_id: str) -> float | None:
        try:
            daily = await self._energy.get_daily(household_id)
        except EnergyNotFoundError:
            return None
        amount = getattr(daily, "estimated_savings", None)
        return None if amount is None else float(amount)


def _matches(rule: AutomationRule, surplus: float | None, soc: float | None) -> bool:
    if not rule.enabled or rule.mode == "disabled":
        return False
    if rule.surplus_kw_min is not None and (surplus is None or surplus <= rule.surplus_kw_min):
        return False
    if rule.soc_percent_min is not None and (soc is None or soc <= rule.soc_percent_min):
        return False
    return True


def _insight_text(advice: RecommendationOut) -> str | None:
    if advice.best_device:
        device = str(advice.best_device.get("device", "a device")).replace("_", " ")
        reason = advice.best_device.get("reason") or "Solar surplus can cover this load."
        return f"Run the {device} now. {reason}"
    if advice.abnormal_consumption:
        return "Home use is unusually high compared with recent hours."
    window = advice.surplus_window or {}
    if window.get("start_hour") and window.get("end_hour"):
        return f"Solar surplus window is {window['start_hour']} to {window['end_hour']}."
    return None


def _notification_out(row: HomeNotification) -> NotificationOut:
    return notification_out(row)


def _rule_out(row: AutomationRule) -> AutomationOut:
    return AutomationOut(
        id=row.id,
        name=row.name,
        device=row.device,
        command=row.command,
        surplus_kw_min=row.surplus_kw_min,
        soc_percent_min=row.soc_percent_min,
        mode=row.mode,  # type: ignore[arg-type]
        enabled=row.enabled,
    )
