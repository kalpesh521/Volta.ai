"""The ambient agents' HTTP surface: recommendations and reports, mounted together (one include in `app/main.py`)."""
from fastapi import APIRouter

from app.agents_platform.api.recommendations import router as recommendations_router
from app.agents_platform.api.reports import router as reports_router

router = APIRouter()
router.include_router(recommendations_router)
router.include_router(reports_router)
