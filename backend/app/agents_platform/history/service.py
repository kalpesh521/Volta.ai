"""
Storing and serving conversation history. Everything here is scoped by the owner's user id.

The rules, in one place:

* **On by default, two switches.** The server switch `AI_HISTORY_STORE_ANSWERS` (default true; false = `record_turn`
  writes nothing and every read raises `HistoryDisabledError`, 404 `history_disabled`) and each user's own
  "Save my Suryaa chats" (`users.assistant_history_enabled`, default on). A user who turns it off gets no new rows;
  what was saved stays readable and deletable until it expires.
* **Masked, always.** The question arrives already masked by the input guard (tokens such as `<EMAIL_1>`); the answer is
  taken *before* the service restores values from the PII vault. Both then go through `sanitize`, which turns any token
  into its `[hidden ...]` placeholder and redacts personal data that slipped into text. The vault is never touched.
* **A refused input is never stored.** A blocked message (an injection attempt, a card number, a password) is not
  history: the refusal is not an answer to remember, and the text may be exactly what must not be kept.
* **Owner only.** A conversation id that does not exist or belongs to someone else is the same 404.
* **Bounded.** `purge_history` deletes messages older than `AI_HISTORY_RETENTION_DAYS`, orphans of a deleted
  conversation, and, when the feature is off, everything left over from when it was on.
* **Never in the way.** A failure to store is logged and swallowed (in a savepoint): the user still gets the answer.
"""
from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Awaitable, Callable, Mapping, Sequence
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents_platform.conversations import (
    AssistantConversation,
    ConversationNotFoundError,
    ConversationRef,
    thread_id_for,
)
from app.agents_platform.guardrails.input_guard import Decision
from app.agents_platform.guardrails.pii.masker import redact_leaks, restore
from app.agents_platform.history.models import AssistantFeedback, AssistantMessage, utcnow
from app.agents_platform.history.schemas import (
    AnswerFieldsOut,
    ConversationSummaryOut,
    HistoryDeleteOut,
    MessageOut,
    MessagesOut,
)
from app.ai.config import AISettings
from app.core.exceptions import AppError
from app.modules.assistant.domain.answer_format import ANSWER_FORMATS, LEGACY_FORMAT
from app.models.user import User
from app.modules.assistant.domain.answers import ANSWER_TEXT_FIELDS

logger = logging.getLogger("volta.agents.history")

_TEXT_FIELDS = ANSWER_TEXT_FIELDS
ANSWER_FIELDS = (*_TEXT_FIELDS, "data_time")
MAX_TEXT_CHARS = 4000
TITLE_CHARS = 80

DeleteThreads = Callable[[list[str]], Awaitable[None]]


class HistoryDisabledError(AppError):
    status_code = 404
    code = "history_disabled"

    def __init__(self) -> None:
        super().__init__("Conversation history is not enabled.")


def sanitize(text: str) -> str:
    """Masked text only: no guard token survives (it becomes `[hidden ...]`) and leaked personal data is redacted."""
    cleaned, _ = redact_leaks(restore(text, {}))
    return cleaned[:MAX_TEXT_CHARS]


def sanitize_answer(answer: Mapping[str, str]) -> dict[str, str]:
    stored = {name: sanitize(str(answer.get(name, ""))) for name in _TEXT_FIELDS}
    stored["data_time"] = str(answer.get("data_time", "unavailable"))[:64]
    answer_format = answer.get("format")
    stored["format"] = answer_format if answer_format in ANSWER_FORMATS else LEGACY_FORMAT
    return stored


def _title(question: str) -> str:
    flat = " ".join(question.split())
    return flat if len(flat) <= TITLE_CHARS else flat[: TITLE_CHARS - 1].rstrip() + "…"


def _turn_messages(row: AssistantMessage, feedback: Mapping[str, str] | None = None) -> list[MessageOut]:
    answer = json.loads(row.answer_json)
    stored = {name: answer[name] for name in ("format", *ANSWER_FIELDS) if name in answer}
    fields = AnswerFieldsOut.model_validate(
        {"observation": "", "explanation": "", "recommendation": "", "estimated_impact": "", "data_time": "", **stored}
    )
    # The plain-text form reads as the answer: its summary when it has one (it already answers the question), else the
    # older fields joined, as rows stored before summaries existed were shown.
    content = fields.summary or " ".join(getattr(fields, name) for name in _TEXT_FIELDS if getattr(fields, name))
    return [
        MessageOut(id=f"{row.id}:q", role="user", content=row.question, created_at=row.created_at),
        MessageOut(
            id=f"{row.id}:a",
            role="assistant",
            content=content,
            created_at=row.created_at,
            answer=fields,
            route=row.route,
            confidence=row.confidence,
            fallback_reason=row.fallback_reason,
            request_id=row.request_id,
            feedback=(feedback or {}).get(row.request_id or ""),  # type: ignore[arg-type]
        ),
    ]


class HistoryStore:
    def __init__(self, db: AsyncSession, settings: AISettings, *, delete_threads: DeleteThreads | None = None) -> None:
        self._db = db
        self._settings = settings
        self._delete_threads = delete_threads

    @property
    def enabled(self) -> bool:
        return self._settings.AI_HISTORY_STORE_ANSWERS

    @property
    def retention_days(self) -> int:
        return self._settings.AI_HISTORY_RETENTION_DAYS

    def _require_enabled(self) -> None:
        if not self.enabled:
            raise HistoryDisabledError()

    async def saves_chats(self, user_id: uuid.UUID) -> bool:
        """The user's own switch. An unknown user id falls back to the column default (on)."""
        value = await self._db.scalar(select(User.assistant_history_enabled).where(User.id == user_id))
        return True if value is None else bool(value)

    # --- write -------------------------------------------------------------------------------

    async def record_turn(
        self,
        ref: ConversationRef,
        *,
        question: str,
        answer: Mapping[str, str],
        route: str,
        confidence: str,
        fallback_reason: str | None,
        request_id: str,
        guard_decision: str | None,
    ) -> bool:
        """
        Store one answered turn. Returns True when a row was written.

        `question` must be the guard's masked text and `answer` the answer before vault restoration; both are sanitised
        again here, so a caller's mistake cannot store a raw value that looks like personal data.
        """
        if not self.enabled or guard_decision == Decision.BLOCK.value:
            return False
        if not await self.saves_chats(ref.user_id):
            return False  # the user switched "Save my Suryaa chats" off
        try:
            async with self._db.begin_nested():
                created_at = await self._next_turn_time(ref.id)
                self._db.add(
                    AssistantMessage(
                        conversation_id=ref.id,
                        user_id=ref.user_id,
                        household_id=ref.household_id,
                        question=sanitize(question),
                        answer_json=json.dumps(sanitize_answer(answer), ensure_ascii=False),
                        route=route,
                        confidence=confidence,
                        fallback_reason=fallback_reason,
                        request_id=request_id,
                        created_at=created_at,
                    )
                )
        except Exception:
            logger.exception("history: could not store a turn request_id=%s", request_id)
            return False
        return True

    async def _next_turn_time(self, conversation_id: str) -> datetime:
        """
        The stored time for a new turn: now, but never at or before the conversation's latest turn.

        Turns are read back ordered by `created_at` (then the random id), so a wall clock that steps backwards between
        two turns (NTP corrections, WSL and VM clock drift) would otherwise put a later turn before an earlier one and
        make pages repeat or skip a turn. Bumping by a microsecond keeps the order the turns were asked in.
        """
        now = utcnow()
        latest = await self._db.scalar(
            select(func.max(AssistantMessage.created_at)).where(AssistantMessage.conversation_id == conversation_id)
        )
        if latest is None:
            return now
        if latest.tzinfo is None:  # SQLite hands timestamps back without a zone; they are stored in UTC
            latest = latest.replace(tzinfo=timezone.utc)
        return max(now, latest + timedelta(microseconds=1))

    # --- read --------------------------------------------------------------------------------

    async def _owned(self, user_id: uuid.UUID, conversation_id: str) -> AssistantConversation:
        row = (
            await self._db.execute(
                select(AssistantConversation).where(
                    AssistantConversation.id == conversation_id, AssistantConversation.user_id == user_id
                )
            )
        ).scalar_one_or_none()
        if row is None:
            raise ConversationNotFoundError()
        return row

    async def list_conversations(
        self, user_id: uuid.UUID, *, limit: int = 50, offset: int = 0, household_id: str | None = None
    ) -> list[ConversationSummaryOut]:
        """
        The user's conversations that have stored turns, most recent first; only one home's when `household_id` is
        given. The user filter always applies, so naming someone else's home returns nothing.
        """
        self._require_enabled()
        mine = [AssistantConversation.user_id == user_id, AssistantMessage.user_id == user_id]
        if household_id is not None:
            mine.append(AssistantConversation.household_id == household_id)
        counted = (
            await self._db.execute(
                select(AssistantConversation, func.count(AssistantMessage.id))
                .join(AssistantMessage, AssistantMessage.conversation_id == AssistantConversation.id)
                .where(*mine)
                .group_by(AssistantConversation.id)
                .order_by(AssistantConversation.last_active_at.desc(), AssistantConversation.id)
                .limit(limit)
                .offset(offset)
            )
        ).all()
        if not counted:
            return []
        ids = [row.id for row, _ in counted]
        ranked = (
            select(
                AssistantMessage.conversation_id.label("cid"),
                AssistantMessage.question.label("question"),
                func.row_number()
                .over(
                    partition_by=AssistantMessage.conversation_id,
                    order_by=(AssistantMessage.created_at, AssistantMessage.id),
                )
                .label("n"),
            )
            .where(AssistantMessage.conversation_id.in_(ids), AssistantMessage.user_id == user_id)
            .subquery()
        )
        firsts = dict(
            (await self._db.execute(select(ranked.c.cid, ranked.c.question).where(ranked.c.n == 1))).all()
        )
        return [
            ConversationSummaryOut(
                id=row.id,
                household_id=row.household_id,
                title=_title(firsts.get(row.id, "")),
                turns=turns,
                created_at=row.created_at,
                last_active_at=row.last_active_at,
            )
            for row, turns in counted
        ]

    async def messages(
        self, user_id: uuid.UUID, conversation_id: str, *, limit: int = 100, offset: int = 0
    ) -> MessagesOut:
        """The stored turns of one conversation, oldest first, as alternating user and assistant messages."""
        self._require_enabled()
        conversation = await self._owned(user_id, conversation_id)
        return await self._conversation_messages(conversation, limit=limit, offset=offset)

    async def _conversation_messages(
        self, conversation: AssistantConversation, *, limit: int | None, offset: int = 0
    ) -> MessagesOut:
        query = (
            select(AssistantMessage)
            .where(
                AssistantMessage.conversation_id == conversation.id,
                AssistantMessage.user_id == conversation.user_id,
            )
            .order_by(AssistantMessage.created_at, AssistantMessage.id)
            .offset(offset)
        )
        if limit is not None:
            query = query.limit(limit)
        rows = list((await self._db.execute(query)).scalars())
        total = (
            await self._db.execute(
                select(func.count(AssistantMessage.id)).where(
                    AssistantMessage.conversation_id == conversation.id,
                    AssistantMessage.user_id == conversation.user_id,
                )
            )
        ).scalar_one()
        ratings = dict(
            (
                await self._db.execute(
                    select(AssistantFeedback.message_id, AssistantFeedback.rating).where(
                        AssistantFeedback.conversation_id == conversation.id,
                        AssistantFeedback.user_id == conversation.user_id,
                    )
                )
            ).all()
        )
        return MessagesOut(
            conversation_id=conversation.id,
            household_id=conversation.household_id,
            messages=[m for row in rows for m in _turn_messages(row, ratings)],
            turns=total,
            retention_days=self.retention_days,
        )

    async def export(self, user_id: uuid.UUID) -> list[MessagesOut]:
        """Everything stored for this user, every conversation, oldest conversation first."""
        self._require_enabled()
        conversations = (
            await self._db.execute(
                select(AssistantConversation)
                .join(AssistantMessage, AssistantMessage.conversation_id == AssistantConversation.id)
                .where(AssistantConversation.user_id == user_id)
                .group_by(AssistantConversation.id)
                .order_by(AssistantConversation.created_at, AssistantConversation.id)
            )
        ).scalars()
        return [await self._conversation_messages(c, limit=None) for c in list(conversations)]

    # --- erase -------------------------------------------------------------------------------

    async def delete_conversation(self, user_id: uuid.UUID, conversation_id: str) -> HistoryDeleteOut:
        """Hard delete: stored turns, the conversation row and its checkpoints (the thread memory)."""
        self._require_enabled()
        conversation = await self._owned(user_id, conversation_id)
        return await self._erase([conversation])

    async def delete_all(self, user_id: uuid.UUID) -> HistoryDeleteOut:
        """Hard delete everything of this user: every conversation, its stored turns and its checkpoints."""
        self._require_enabled()
        conversations = list(
            (
                await self._db.execute(select(AssistantConversation).where(AssistantConversation.user_id == user_id))
            ).scalars()
        )
        return await self._erase(conversations)

    async def _erase(self, conversations: Sequence[AssistantConversation]) -> HistoryDeleteOut:
        if not conversations:
            return HistoryDeleteOut(deleted_conversations=0, deleted_messages=0)
        ids = [c.id for c in conversations]
        owners = {c.user_id for c in conversations}
        # Messages first, then checkpoints, then the row: a failure in between leaves a conversation that can be
        # deleted again, never a stored message that nothing points to.
        removed = await self._db.execute(
            delete(AssistantMessage)
            .where(AssistantMessage.conversation_id.in_(ids), AssistantMessage.user_id.in_(owners))
            .execution_options(synchronize_session=False)
        )
        await self._db.execute(
            delete(AssistantFeedback)
            .where(AssistantFeedback.conversation_id.in_(ids), AssistantFeedback.user_id.in_(owners))
            .execution_options(synchronize_session=False)
        )
        if self._delete_threads is not None:
            await self._delete_threads([thread_id_for(c) for c in conversations])
        for conversation in conversations:
            await self._db.delete(conversation)
        await self._db.flush()
        return HistoryDeleteOut(deleted_conversations=len(ids), deleted_messages=removed.rowcount or 0)


async def purge_history(db: AsyncSession, settings: AISettings, *, now: datetime | None = None) -> int:
    """
    The retention sweep for stored history. Returns how many messages were removed; the caller commits.

    Runs whatever the flag says, because the flag may have been turned off after rows were stored:
    * feature off: every stored message goes (storing is not permitted, so any row is a leftover);
    * feature on: messages older than `AI_HISTORY_RETENTION_DAYS`;
    * always: orphans whose conversation no longer exists (the conversation sweep removed it).
    """
    removed = 0
    if not settings.AI_HISTORY_STORE_ANSWERS:
        result = await db.execute(delete(AssistantMessage).execution_options(synchronize_session=False))
        removed += result.rowcount or 0
    else:
        cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=settings.AI_HISTORY_RETENTION_DAYS)
        result = await db.execute(
            delete(AssistantMessage)
            .where(AssistantMessage.created_at < cutoff)
            .execution_options(synchronize_session=False)
        )
        removed += result.rowcount or 0
    orphans = await db.execute(
        delete(AssistantMessage)
        .where(AssistantMessage.conversation_id.not_in(select(AssistantConversation.id)))
        .execution_options(synchronize_session=False)
    )
    removed += orphans.rowcount or 0
    # Feedback follows the same clock and the same orphan rule; it is not counted as a removed message.
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=settings.AI_HISTORY_RETENTION_DAYS)
    await db.execute(
        delete(AssistantFeedback)
        .where(
            (AssistantFeedback.updated_at < cutoff)
            | AssistantFeedback.conversation_id.not_in(select(AssistantConversation.id))
        )
        .execution_options(synchronize_session=False)
    )
    logger.info("history purge removed_messages=%d enabled=%s", removed, settings.AI_HISTORY_STORE_ANSWERS)
    return removed
