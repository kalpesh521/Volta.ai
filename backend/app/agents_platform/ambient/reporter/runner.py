"""
One report for one household and one period.

    already stored for (home, kind, period start)?  -> skip (idempotent)
    read the period's days and the previous period's days (day by day, gaps are gaps)
    no day with readings?  -> `no_data`, nothing stored (a later run, with data, will store it)
    bill estimate from the Bill & Tariff engine, on the home's own tariff settings (`home_tariff`); the engine builds the body and the deterministic narrative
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
from app.agents_platform.ambient.home_tariff import HomeTariffLoader, load_home_tariff, profile_meter_type
from app.agents_platform.ambient.narration import NarrationItem, Narrator, NarrationSource
from app.agents_platform.ambient.reporter.bill import estimate_bill
from app.agents_platform.ambient.reporter.engine import build_report
from app.agents_platform.ambient.reporter.notify import ReportEmailer
from app.agents_platform.ambient.reporter.periods import Period, PeriodKind, previous_period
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
        emailer: ReportEmailer | None = None,
        tariff_loader: HomeTariffLoader = load_home_tariff,
    ) -> None:
        self._emailer = emailer
        self._tariff_loader = tariff_loader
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
        # Net-metering banking runs month to month: the opening balance is what last month's report carried out.
        banked_in = await service.banked_units_after(target.household_id, previous) if period.kind is PeriodKind.MONTHLY else 0.0
        bill = (
            estimate_bill(
                totals=sum_days(days),
                period=period,
                discom=onboarding.discom,
                flat_rate=profile.tariff_rate,
                export_credit=profile.export_credit_inr_per_kwh,
                sanctioned_load_kw=onboarding.sanctioned_load_kw,
                banked_units_in=banked_in,
                home=await self._tariff_loader(db, target),
                meter_type=profile_meter_type(profile),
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

        html, text = render_html(body), render_text(body)
        try:
            await service.store(target, period, body, html=html, text=text)
        except ReportAlreadyExistsError:
            return RunResult("skipped")
        AMBIENT_ITEMS.labels(job=JOB, kind=period.kind.value).inc()
        if self._emailer is not None:
            try:
                await self._emailer.send(db, target.user_id, body, html, text)
            except Exception:  # noqa: BLE001 - the stored report is the product; its email is a copy
                logger.exception("report email could not be prepared for home %s", target.household_id)
        return RunResult("generated")
