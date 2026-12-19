"""
Quarantine on block: when the provenance gate blocks an action because a document passage told an AI to do it, withhold
the chunk behind that passage from retrieval, so the same text cannot be served to the next agent or the in-app chat.

Rules
-----
* Only the caller's OWN private document is changed (`scope == "private"` and `owner_user_id == principal.user_id`).
  Every chunk whose content contains the excerpt is set `quarantined=True` (retrieval already skips those:
  `KnowledgeRepository.candidates` and the Postgres candidate SQL filter on it) and the document's
  `quarantined_chunk_count` grows by the number of chunks newly withheld.
* A shared (admin-published, reviewed) document is never changed from an MCP call: one user's agent must not be able
  to remove text every home relies on. It is logged at WARNING for an admin to review, outcome REPORTED.
* Anything else (unknown id, another user's private document, no chunk matched) is NOT_FOUND. The sink never raises:
  an unexpected error is logged and reported as NOT_FOUND, and the change runs in a SAVEPOINT so a failure here cannot
  spoil the caller's transaction (the audit row of the block is written in the same session).

Matching
--------
The client saw `retrieval._excerpt(content)`: whitespace collapsed to single spaces, cut at 479 characters plus "…",
then PII-masked again and capped at `MCP_EXCERPT_MAX_CHARS` by `tools.py`. So the excerpt is a (possibly truncated)
prefix of the whitespace-normalised chunk. The needle is the excerpt without a trailing ellipsis, whitespace-normalised,
first `NEEDLE_CHARS` characters; a chunk matches when its normalised content (or its re-masked content, in case the
second masking pass changed something) contains the needle. A needle shorter than `MIN_NEEDLE_CHARS` must equal the
whole normalised chunk, so a short, common phrase cannot quarantine unrelated chunks.

Known limits
------------
* An excerpt cut in the middle of a masked token or changed by a newer masking rule may not match: NOT_FOUND, and the
  block itself still stands.
* Quarantined chunks stay stored (for review) and are counted on the document; un-quarantining is a manual admin step.
"""
from __future__ import annotations

import logging
import re
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents_platform.guardrails.pii.masker import mask
from app.mcp_server.contracts import Principal, QuarantineOutcome, SourceKind, UntrustedExcerpt
from app.modules.knowledge.enums import Scope
from app.modules.knowledge.models import KnowledgeChunk, KnowledgeDocument
from app.modules.knowledge.repository import KnowledgeRepository

logger = logging.getLogger("volta.mcp")

NEEDLE_CHARS = 200
MIN_NEEDLE_CHARS = 20
_PREVIEW_CHARS = 60
_WS = re.compile(r"\s+")

__all__ = ["DbQuarantineSink", "needle_of", "chunk_matches"]


def _normalise(text: str) -> str:
    return _WS.sub(" ", text or "").strip()


def needle_of(excerpt_text: str) -> str:
    """The part of an excerpt that must appear in the chunk: no trailing ellipsis, normalised, at most NEEDLE_CHARS."""
    text = _normalise(excerpt_text)
    while text.endswith("…") or text.endswith("..."):
        text = text[:-1] if text.endswith("…") else text[:-3]
        text = text.rstrip()
    return text[:NEEDLE_CHARS].rstrip()


def chunk_matches(needle: str, content: str) -> bool:
    if not needle:
        return False
    candidates = (_normalise(content), _normalise(mask(content).text))
    if len(needle) < MIN_NEEDLE_CHARS:
        return any(candidate == needle for candidate in candidates)
    return any(needle in candidate for candidate in candidates)


class DbQuarantineSink:
    """`QuarantineSink` over the knowledge tables, in the caller's session (the caller commits)."""

    def __init__(self, session: AsyncSession, *, enabled: bool) -> None:
        self._session = session
        self._enabled = enabled

    async def quarantine(self, principal: Principal, excerpt: UntrustedExcerpt) -> QuarantineOutcome:
        if not self._enabled:
            return QuarantineOutcome.DISABLED
        try:
            async with self._session.begin_nested():  # a failure rolls back this work only, not the caller's
                return await self._quarantine(principal, excerpt)
        except Exception:
            logger.exception("mcp quarantine failed doc=%s", excerpt.source.ref[:64])
            return QuarantineOutcome.NOT_FOUND

    async def _quarantine(self, principal: Principal, excerpt: UntrustedExcerpt) -> QuarantineOutcome:
        if excerpt.source.kind is not SourceKind.KNOWLEDGE:
            return QuarantineOutcome.NOT_FOUND
        try:
            document_id = uuid.UUID(excerpt.source.ref)
        except (ValueError, AttributeError, TypeError):
            return QuarantineOutcome.NOT_FOUND
        repo = KnowledgeRepository(self._session)
        document = await self._session.get(KnowledgeDocument, document_id)
        if document is None:
            return QuarantineOutcome.NOT_FOUND
        preview = _normalise(excerpt.text)[:_PREVIEW_CHARS]
        if document.scope == Scope.SHARED.value:
            logger.warning(
                "mcp gate blocked an instruction in a SHARED document; admin review needed doc=%s title=%r "
                "user=%s client=%s preview=%r",
                document.id,
                document.title[:80],
                principal.user_id,
                principal.client_id,
                preview,
            )
            return QuarantineOutcome.REPORTED
        if document.scope != Scope.PRIVATE.value or document.owner_user_id != principal.user_id:
            return QuarantineOutcome.NOT_FOUND

        needle = needle_of(excerpt.text)
        chunks: list[KnowledgeChunk] = [
            chunk for chunk in await repo.chunks_of(document_id) if chunk_matches(needle, chunk.content)
        ]
        if not chunks:
            return QuarantineOutcome.NOT_FOUND
        newly = 0
        for chunk in chunks:
            if not chunk.quarantined:
                chunk.quarantined = True
                newly += 1
        document.quarantined_chunk_count = (document.quarantined_chunk_count or 0) + newly
        await self._session.flush()
        logger.warning(
            "mcp quarantined chunks doc=%s user=%s client=%s matched=%d newly=%d preview=%r",
            document.id,
            principal.user_id,
            principal.client_id,
            len(chunks),
            newly,
            preview,
        )
        return QuarantineOutcome.QUARANTINED
