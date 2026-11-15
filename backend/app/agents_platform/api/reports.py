"""
Reports over HTTP (tracker 4.4).

  GET /v2/assistant/reports                list (`?kind=weekly|monthly`, `?limit=`)
  GET /v2/assistant/reports/{id}           the JSON body
  GET /v2/assistant/reports/{id}/html      the rendered page (served with a locked-down Content-Security-Policy)
  GET /v2/assistant/reports/{id}/text      the plain-text version

Same scoping and errors as the recommendations API: the caller's home (or `?household_id=` for another home they own),
an unknown, foreign or other-home id is a 404, a malformed id or filter is a 400.

Do not add `from __future__ import annotations` in this file: FastAPI resolves the annotations of dependencies.
"""
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import HTMLResponse, PlainTextResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents_platform.ambient.reporter.render import CSP
from app.agents_platform.ambient.reporter.schemas import ReportListOut, ReportOut, ReportSummaryOut
from app.agents_platform.ambient.reporter.service import ReportService
from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.user import User
from app.modules.energy.access import require_my_completed_system
from app.modules.onboarding.models import SolarSystem

router = APIRouter(prefix="/v2/assistant/reports", tags=["assistant-reports"])

_PRIVATE_HEADERS = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}


def get_report_service(db: AsyncSession = Depends(get_db)) -> ReportService:
    return ReportService(db)


@router.get("", response_model=ReportListOut, summary="Weekly and monthly reports for a home")
async def list_reports(
    kind: Literal["weekly", "monthly"] | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    user: User = Depends(get_current_user),
    system: SolarSystem = Depends(require_my_completed_system),
    service: ReportService = Depends(get_report_service),
) -> ReportListOut:
    rows = await service.list(user.id, system.household_id, kind=kind, limit=limit)
    return ReportListOut(household_id=system.household_id, items=[ReportSummaryOut.from_row(r) for r in rows], count=len(rows))


@router.get("/{report_id}", response_model=ReportOut)
async def get_report(
    report_id: uuid.UUID,
    user: User = Depends(get_current_user),
    system: SolarSystem = Depends(require_my_completed_system),
    service: ReportService = Depends(get_report_service),
) -> ReportOut:
    return ReportOut.from_row(await service.get(user.id, system.household_id, report_id))


@router.get("/{report_id}/html", response_class=HTMLResponse, summary="The report as a web page")
async def get_report_html(
    report_id: uuid.UUID,
    user: User = Depends(get_current_user),
    system: SolarSystem = Depends(require_my_completed_system),
    service: ReportService = Depends(get_report_service),
) -> HTMLResponse:
    row = await service.get(user.id, system.household_id, report_id)
    return HTMLResponse(row.html, headers={**_PRIVATE_HEADERS, "Content-Security-Policy": CSP})


@router.get("/{report_id}/text", response_class=PlainTextResponse, summary="The report as plain text")
async def get_report_text(
    report_id: uuid.UUID,
    user: User = Depends(get_current_user),
    system: SolarSystem = Depends(require_my_completed_system),
    service: ReportService = Depends(get_report_service),
) -> PlainTextResponse:
    row = await service.get(user.id, system.household_id, report_id)
    return PlainTextResponse(row.plain_text, headers=_PRIVATE_HEADERS)
