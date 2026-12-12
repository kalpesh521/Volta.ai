"""
Bill check, upgrade what-if and tariff presets.

  GET  /bills/{document_id}/check     owner JWT; the bill's home must be the caller's
  POST /energy/me/what-if             owner JWT; ?household_id= optional (primary home otherwise)
  GET  /energy/me/net-metering        owner JWT; ?household_id= optional; banked units (net-metering homes only)
  GET  /tariffs/presets               logged-in user; illustrative DISCOM tariffs to pre-fill Tariff settings

Do not add `from __future__ import annotations` here (FastAPI must resolve the body types at import).
"""
import uuid

from fastapi import APIRouter, Depends

from app.agents_platform.agents.bill_tariff.home import tariff_presets
from app.core.deps import get_current_user
from app.models.user import User
from app.modules.billing.schemas import BillCheckOut, NetMeteringOut, TariffPresetOut, WhatIfIn, WhatIfOut
from app.modules.billing.service import BillingService
from app.modules.energy.access import require_my_completed_system
from app.modules.energy.deps import get_energy_service
from app.modules.energy.service import EnergyService
from app.modules.knowledge.deps import get_knowledge_service
from app.modules.knowledge.service import KnowledgeService
from app.modules.onboarding.deps import get_onboarding_repository
from app.modules.onboarding.models import SolarSystem
from app.modules.onboarding.repository import OnboardingRepository

router = APIRouter(tags=["billing"])


def get_billing_service(
    energy: EnergyService = Depends(get_energy_service),
    knowledge: KnowledgeService = Depends(get_knowledge_service),
    onboarding: OnboardingRepository = Depends(get_onboarding_repository),
) -> BillingService:
    return BillingService(energy, knowledge, onboarding)


@router.get("/bills/{document_id}/check", response_model=BillCheckOut, summary="Check an uploaded bill against the meter")
async def check_bill(
    document_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    service: BillingService = Depends(get_billing_service),
) -> BillCheckOut:
    return await service.check_bill(current_user.id, document_id)


@router.post("/energy/me/what-if", response_model=WhatIfOut, summary="Price adding panels or a battery to this home")
async def what_if(
    body: WhatIfIn,
    system: SolarSystem = Depends(require_my_completed_system),
    service: BillingService = Depends(get_billing_service),
) -> WhatIfOut:
    return await service.what_if(system, body)


@router.get(
    "/energy/me/net-metering",
    response_model=NetMeteringOut,
    summary="Banked units (credit carried forward) for a net-metering home",
)
async def net_metering(
    system: SolarSystem = Depends(require_my_completed_system),
    service: BillingService = Depends(get_billing_service),
) -> NetMeteringOut:
    return await service.net_metering(system)


@router.get("/tariffs/presets", response_model=list[TariffPresetOut], summary="Illustrative DISCOM tariff presets")
async def list_tariff_presets(_: User = Depends(get_current_user)) -> list[TariffPresetOut]:
    return [TariffPresetOut.of(p) for p in tariff_presets()]
