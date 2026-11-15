"""
Temporary static energy console for backend testing.

Served from the FastAPI process so login + /energy/* + /ws/energy share one
origin (no CORS, no extra Vite port). React will replace this later; the API
contract stays.
"""
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from app.core.config import settings

router = APIRouter(tags=["dev-ui"], include_in_schema=False)

_REPO_ROOT = Path(__file__).resolve().parents[2]
_PUBLIC = _REPO_ROOT / "frontend" / "public"
_CONSOLE = _PUBLIC / "energy-console.html"
_MEMORY_PAGE = _PUBLIC / "suryaa-memory.html"


def _page(path: Path, missing: str) -> Path:
    """A static page, served outside production only (like the rest of this temporary UI)."""
    if settings.ENVIRONMENT.lower() == "production":
        raise HTTPException(status_code=404, detail="Not found")
    if not path.is_file():
        raise HTTPException(status_code=404, detail=missing)
    return path


def _console_file() -> Path:
    return _page(_CONSOLE, "energy console missing")


@router.get("/ui")
@router.get("/ui/energy")
@router.get("/ui/energy-console.html")
async def energy_console() -> FileResponse:
    return FileResponse(_console_file(), media_type="text/html; charset=utf-8")


@router.get("/ui/memory")
@router.get("/ui/suryaa-memory.html")
async def memory_page() -> FileResponse:
    """The "What Suryaa remembers" page: list, add, edit, delete and export the facts saved for the signed-in user's home."""
    return FileResponse(_page(_MEMORY_PAGE, "memory page missing"), media_type="text/html; charset=utf-8")
