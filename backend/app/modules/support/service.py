"""
Contact-form logic: store the request, then queue the emails.

Both emails go through the `MailPort` given by the router, which is `DeferredMailer` in production: they are queued only after
the request's transaction commits, so a rolled-back insert never produces an email about a request that does not exist.
Email trouble never fails the request (the port returns a status instead of raising): the row is the source of truth.
"""
from __future__ import annotations

import logging
import secrets
import uuid
from datetime import datetime, timezone

from app.core.config import Settings
from app.modules.mail.mailer import MailPort
from app.modules.support.models import SupportRequest
from app.modules.support.repository import SupportRequestRepository
from app.modules.support.schemas import TOPIC_LABELS, ContactReceipt, ContactRequest

logger = logging.getLogger("volta.support")

# No 0/O, 1/I/L: the reference is read out over the phone and typed back.
_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
_REFERENCE_PREFIX = "VLT-"
_REFERENCE_LENGTH = 6
_MAX_REFERENCE_ATTEMPTS = 5


def new_reference() -> str:
    return _REFERENCE_PREFIX + "".join(secrets.choice(_ALPHABET) for _ in range(_REFERENCE_LENGTH))


class SupportService:
    def __init__(self, repo: SupportRequestRepository, mailer: MailPort, config: Settings) -> None:
        self._repo = repo
        self._mailer = mailer
        self._config = config

    async def submit(self, data: ContactRequest, *, user_id: uuid.UUID | None) -> ContactReceipt:
        if data.website:
            # Honeypot filled: answer like a success so the bot learns nothing, but store and send nothing.
            logger.info("support request dropped: honeypot filled")
            return ContactReceipt(reference=new_reference(), created_at=datetime.now(timezone.utc))

        request = await self._repo.add(
            SupportRequest(
                reference=await self._unique_reference(),
                user_id=user_id,
                name=data.name,
                email=str(data.email),
                topic=data.topic.value,
                subject=data.subject,
                message=data.message,
            )
        )
        topic_label = TOPIC_LABELS[data.topic]
        inbox = self._config.SUPPORT_INBOX_EMAIL.strip()
        if inbox:
            self._mailer.send(
                "support_request",
                inbox,
                reference=request.reference,
                name=request.name,
                email=request.email,
                topic=topic_label,
                subject=request.subject,
                message=request.message,
                account="yes" if user_id else "no",
            )
        else:
            logger.warning("SUPPORT_INBOX_EMAIL is not set: request %s stored but nobody was emailed", request.reference)
        self._mailer.send(
            "support_ack",
            request.email,
            reference=request.reference,
            topic=topic_label,
            reply_time=self._config.SUPPORT_REPLY_TIME,
        )
        logger.info("support request stored reference=%s topic=%s", request.reference, request.topic)
        return ContactReceipt(reference=request.reference, created_at=request.created_at)

    async def _unique_reference(self) -> str:
        # 31^6 ≈ 887 million references: a clash is rare, but the column is unique, so check rather than hope.
        for _ in range(_MAX_REFERENCE_ATTEMPTS):
            reference = new_reference()
            if not await self._repo.reference_exists(reference):
                return reference
        raise RuntimeError("could not allocate a unique support reference")

