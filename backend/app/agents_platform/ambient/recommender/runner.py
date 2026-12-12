"""
One Recommender run for one household, and the adapter that feeds it.

    has the run been done for this local day?  -> skip (idempotent)
    read the forecast, the optimizer (only if the plan allows it) and recent history, each failing on its own
    engine: rank, tier-gate, dedupe against what was issued recently, cap at three
    wording: deterministic, or polished by the Narrator (every number grounded, else the deterministic text)
    store the items and the run marker in one transaction

The run key is the local date in `AI_AMBIENT_TIMEZONE` ("2026-11-14"); an event-driven run uses "2026-11-14:event", so
a home gets at most one scheduled and one event run per day. A home with no usable data at all still gets a marker
(`no_data`), so the worker does not retry it every pass; it is picked up on the next local day.
"""
from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents_platform.agents.planning_data import GatewayPlanningData
from app.agents_platform.ambient.common import Clock, HouseholdTarget, local_day, service_zone, utcnow
from app.agents_platform.ambient.home_tariff import HomeTariffLoader, load_home_tariff
from app.agents_platform.ambient.narration import NarrationItem, Narrator
from app.agents_platform.ambient.recommender.engine import recommend
from app.agents_platform.ambient.recommender.models import RecommenderInputs
from app.agents_platform.ambient.recommender.service import RecommendationService, RunAlreadyRecordedError
from app.agents_platform.ambient.recommender.signals import collect_signals
from app.agents_platform.contracts import AgentName
from app.agents_platform.registry.entitlements import EntitlementRules
from app.ai.config import AISettings
from app.core.metrics import AMBIENT_ITEMS
from app.modules.assistant.tools.gateway import EnergyDataGateway
from app.modules.energy.service import EnergyService
from app.modules.onboarding.repository import OnboardingRepository

logger = logging.getLogger("volta.ambient.recommender")

JOB = "recommender"
GatewayFactory = Callable[[AsyncSession, HouseholdTarget], Awaitable[EnergyDataGateway | None]]


@dataclass(frozen=True)
class RunResult:
    outcome: str  # generated | empty | no_data | skipped
    produced: int = 0


def run_key_for(day, *, event: bool) -> str:
    return f"{day.isoformat()}:event" if event else day.isoformat()


class RecommenderRunner:
    def __init__(
        self,
        *,
        energy: EnergyService | None,
        narrator: Narrator,
        settings: AISettings,
        clock: Clock = utcnow,
        rules: EntitlementRules | None = None,
        gateway_factory: GatewayFactory | None = None,
        tariff_loader: HomeTariffLoader = load_home_tariff,
    ) -> None:
        self._narrator = narrator
        self._tariff_loader = tariff_loader
        self._settings = settings
        self._clock = clock
        self._rules = rules or EntitlementRules.from_settings(settings)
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

    def current_run_key(self, *, event: bool) -> str:
        return run_key_for(local_day(self._clock(), self._zone), event=event)

    async def run(self, db: AsyncSession, target: HouseholdTarget, *, event: bool = False) -> RunResult:
        now = self._clock()
        run_key = run_key_for(local_day(now, self._zone), event=event)
        service = RecommendationService(db, clock=self._clock)
        if await service.has_run(target.household_id, run_key):
            return RunResult("skipped")
        gateway = await self._gateway_factory(db, target)
        if gateway is None:
            return RunResult("skipped")

        optimizer_allowed = self._rules.for_tier(target.tier).allows(AgentName.OPTIMIZER)
        signals = await collect_signals(
            data=GatewayPlanningData(gateway),
            daily=gateway,
            now=now,
            settings=self._settings,
            zone=self._zone,
            optimizer_allowed=optimizer_allowed,
            clock=self._clock,
            home_tariff=await self._tariff_loader(db, target),
        )
        if not signals.has_data:
            return await self._store(service, target, run_key, [], {}, "no_data")

        result = recommend(
            RecommenderInputs(
                now=now,
                forecast=signals.forecast,
                optimizer=signals.optimizer,
                history=signals.history,
                optimizer_allowed=optimizer_allowed,
                recent_keys=await service.recent_keys(target.household_id, days=self._settings.AI_RECOMMENDER_DEDUPE_DAYS),
                max_items=self._settings.AI_RECOMMENDER_MAX_ITEMS,
                home=signals.home,
            )
        )
        narrated = {}
        if result.items:
            outcome = await self._narrator.narrate(
                [NarrationItem(r.candidate.dedupe_key, r.candidate.body, r.candidate.facts) for r in result.items],
                purpose=JOB,
            )
            narrated = {n.key: n for n in outcome.items}
        return await self._store(service, target, run_key, list(result.items), narrated, "generated" if result.items else "empty")

    async def _store(self, service, target, run_key, items, narrated, outcome) -> RunResult:
        try:
            produced = await service.record_run(target, run_key, items, narrated, outcome=outcome)
        except RunAlreadyRecordedError:
            return RunResult("skipped")  # another worker finished this home first
        for ranked in items:
            AMBIENT_ITEMS.labels(job=JOB, kind=ranked.candidate.kind.value).inc()
        return RunResult(outcome, produced)
