"""Persistence for support requests. Flushes only; the request's `get_db` commits."""
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.support.models import SupportRequest


class SupportRequestRepository:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def reference_exists(self, reference: str) -> bool:
        found = await self._db.execute(select(SupportRequest.id).where(SupportRequest.reference == reference))
        return found.first() is not None

    async def add(self, request: SupportRequest) -> SupportRequest:
        self._db.add(request)
        await self._db.flush()
        await self._db.refresh(request)
        return request
