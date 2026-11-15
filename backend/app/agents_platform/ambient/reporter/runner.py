"""
One report for one household and one period.

    already stored for (home, kind, period start)?  -> skip (idempotent)
    read the period's days and the previous period's days (day by day, gaps are gaps)
    no day with readings?  -> `no_data`, nothing stored (a later run, with data, will store it)
    bill estimate from the Bill & Tariff engine; the engine builds the body and the deterministic narrative
    wording: deterministic, or polished by the Narrator (every number grounded, else the deterministic text)
    render HTML and text from the final body, store all of it once

Concurrent runs for the same home and period can both reach the wording step (one wasted model call); the unique
constraint then lets only one store, and the other reports `skipped`.
"""
from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents_platform.ambient.common import Clock, HouseholdTarget, service_zone, utcnow
from app.agents_platform.ambient.history import load_days, sum_days
from app.agents_platform.ambient.narration import NarrationItem, Narrator, NarrationSource
from app.agents_platform.ambient.reporter.bill import estimate_bill
from app.agents_platform.ambient.reporter.engine import build_report
from app.agents_platform.ambient.reporter.periods import Period, previous_period
from app.agents_platform.ambient.reporter.render import render_html, render_text
from app.agents_platform.ambient.reporter.service import ReportAlreadyExistsError, ReportService
from app.ai.config import AISettings
from app.core.metrics import AMBIENT_ITEMS
from app.modules.assistant.tools.gateway import EnergyDataGateway
from app.modules.energy.service import EnergyService
from app.modules.onboarding.repository import OnboardingRepository

logger = logging.getLogger("volta.ambient.reporter")

JOB = "reporter"
GatewayFactory = Callable[[AsyncSession, HouseholdTarget], Awaitable[EnergyDataGateway | None]]


@dataclass(frozen=True)
class RunResult:
    outcome: str  # generated | no_data | skipped


class ReporterRunner:
    def __init__(
        self,
        *,
        energy: EnergyService | None,
        narrator: Narrator,
        settings: AISettings,
        clock: Clock = utcnow,
        gateway_factory: GatewayFactory | None = None,
    ) -> None:
        self._narrator = narrator
        self._settings = settings
        self._clock = clock
        self._zone = service_zone(settings.AI_AMBIENT_TIMEZONE)
        if gateway_factory is None:
            assert energy is not None, "either an energy service or a gateway factory is needed"

            async def default_factory(db: AsyncSession, target: HouseholdTarget) -> EnergyDataGateway | None:
                system = await OnboardingRepository(db).get_system_by_household(target.household_id)
                if system is None or not system.is_complete or system.user_id != target.user_id:
                    return None
                return EnergyDataGateway(energy, system)

            gateway_factory = default_factory
        self._gateway_factory = gateway_factory

    async def run(self, db: AsyncSession, target: HouseholdTarget, period: Period) -> RunResult:
        service = ReportService(db, clock=self._clock)
        if await service.exists(target.household_id, period):
            return RunResult("skipped")
        gateway = await self._gateway_factory(db, target)
        if gateway is None:
            return RunResult("skipped")

        previous = previous_period(period)
        days = await load_days(gateway, period.days)
        if not days:
            return RunResult("no_data")
        previous_days = await load_days(gateway, previous.days)

        profile, onboarding = gateway.profile(), gateway.onboarding_details()
        bill = (
            estimate_bill(
                totals=sum_days(days),
                period=period,
                discom=onboarding.discom,
                flat_rate=profile.tariff_rate,
                export_credit=profile.export_credit_inr_per_kwh,
                sanctioned_load_kw=onboarding.sanctioned_load_kw,
            )
            if profile.grid_available
            else None
        )
        body = build_report(
            period=period,
            timezone=self._settings.AI_AMBIENT_TIMEZONE,
            days=days,
            previous_days=previous_days,
            previous_period=previous,
            bill=bill,
        )

        narrated = (
            await self._narrator.narrate(
                [NarrationItem("narrative", body.narrative, body.model_dump(mode="json"))], purpose=JOB
            )
        ).get("narrative")
        if narrated.source is NarrationSource.LLM:
            body = body.model_copy(update={"narrative": narrated.text, "narration": "llm"})

        try:
            await service.store(target, period, body, html=render_html(body), text=render_text(body))
        except ReportAlreadyExistsError:
            return RunResult("skipped")
        AMBIENT_ITEMS.labels(job=JOB, kind=period.kind.value).inc()
        return RunResult("generated")
