"""
Erase everything the platform stores about one user (tracker 4.4d).

This is a **service seam**, not an endpoint: `AuthService.delete_account` calls it, and so can an operator handling an erasure
request. The account holder reaches it through `DELETE /auth/me`, which re-authenticates first (`AuthService.delete_own_account`).

What happens, in this order:

1. The ids of the user's LangGraph threads are collected: one per chat conversation, one per device-action proposal.
2. Those checkpoints are deleted. This goes first and is not part of the database transaction: if it fails, nothing else has
   happened and the whole erasure can be retried. (The reverse order could leave checkpoints that nothing points to.)
3. The user's rows are deleted, in the caller's transaction (the caller commits): memory, recommendations and their run
   markers, reports, automation rules (the DSL ones and the legacy v1 ones), notifications, conversations and their stored
   history, queued device commands (the outbox), device overrides of the user's homes, action proposals, the private
   knowledge documents they uploaded (chunks, reviews, bill extraction, and the stored file), the homes with their
   battery, grid and appliances, and the MCP tool-call audit rows.
4. The caller then deletes the account row, which takes the sign-in providers and the tokens with it.

Every query is by the user's id (or by the ids of homes that user owns), so nothing of anyone else is touched.

**Kept on purpose** (`KEPT`, each with its reason): see below. **Not reachable from here** (`NOT_COVERED`): the telemetry
readings in TimescaleDB and the Redis live snapshot are keyed by home id only, live in other stores, and have no delete
API; the Redis platform state (budgets, PII vault) expires by TTL. The user's semantic-cache entries (doc 21) are deleted
here when a cache is passed (`semantic_cache`), and otherwise expire by their TTL.

`test_erasure.py` checks two things: a deleted user leaves no row in any table of `ERASED`, and every table in the schema
that holds a user or home id is listed in exactly one of `ERASED`, `KEPT` or `NOT_PERSONAL`, so a new table cannot be added
without someone deciding what deleting an account does to it.
"""
from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Protocol

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents_platform.agents.device_action.models import ActionProposal, DeviceCommandOutbox, DeviceOverride
from app.agents_platform.ambient.recommender.service import RecommendationService
from app.agents_platform.ambient.reporter.service import ReportService
from app.agents_platform.automation.models import AutomationHomeSettings, AutomationRuleDef
from app.agents_platform.conversations import AssistantConversation, thread_id_for
from app.agents_platform.history.models import AssistantFeedback, AssistantMessage
from app.agents_platform.memory_store.service import MemoryService
from app.ai.checkpointer import CheckpointerProvider
from app.connectors.models import HomeDataConnection
from app.mcp_server.audit_models import McpToolCall
from app.mcp_server.oauth.models import McpOAuthGrant, McpOAuthRefreshToken
from app.modules.assistant.notifications.models import HomeAlertState, HomeNotification, NotificationPreference
from app.modules.assistant.ops.models import AutomationRule
from app.modules.knowledge.enums import Scope
from app.modules.knowledge.models import BillExtraction, KnowledgeChunk, KnowledgeDocument, KnowledgeReview
from app.modules.knowledge.storage import DocumentStorage
from app.modules.onboarding.models import BatteryConfig, GridConfig, SolarSystem, TrackedAppliance
from app.modules.support.models import SupportRequest

logger = logging.getLogger("volta.erasure")

# Tables a user erasure empties of that user's rows. Account-owned rows that go with the user row itself (the ORM cascade of
# `User`) are listed too, because the account deletion as a whole removes them.
ERASED = frozenset(
    {
        "user_memory_items",
        "recommendations",
        "recommender_runs",
        "reports",
        "automation_rule_defs",
        "automation_rules",
        "automation_home_settings",  # the per-home kill switch, keyed by household
        "home_notifications",
        "home_alert_states",  # the alert engine's per-home memory (sustain timers, cooldowns), keyed by household
        "notification_preferences",  # per-user channel choices and quiet hours
        "assistant_feedback",  # thumbs and reasons on Suryaa answers
        "assistant_conversations",
        "assistant_messages",  # the stored, masked conversation history
        "device_command_outbox",
        "device_overrides",
        "action_proposals",
        "knowledge_documents",  # the user's private ones
        "knowledge_chunks",
        "knowledge_reviews",
        "bill_extractions",
        "solar_systems",
        "home_data_connections",  # the home's inverter connection: encrypted vendor credentials, webhook token digest
        "battery_configs",
        "grid_configs",
        "tracked_appliances",
        "support_requests",  # contact-form messages sent while signed in
        "mcp_tool_calls",  # the MCP tool-call audit: which AI client called which tool, when (no arguments)
        "mcp_oauth_grants",  # AI apps the user connected through "Sign in to Volta" (home and approved scopes)
        "mcp_oauth_refresh_tokens",  # those connections' refresh tokens (hashes), erased with their grants
        "auth_providers",  # with the user row
        "refresh_tokens",
        "password_reset_tokens",
        "email_verification_tokens",
        "users",
    }
)

# Tables that hold a user or home id and are kept after an erasure, and why.
KEPT: MappingProxyType[str, str] = MappingProxyType(
    {
        "action_audit_events": (
            "The record of who confirmed or was refused a command that can switch a physical device. It holds ids, event names "
            "and fixed check codes only (no question text, which lives on the erased proposal). Whether to keep, pseudonymise or "
            "expire it is a policy decision (tracker 4.4j)."
        ),
    }
)

# Tables with a user or home column that are not personal data of an account.
NOT_PERSONAL: MappingProxyType[str, str] = MappingProxyType({})

# Where the user's data also lives, and what an erasure here does not reach (tracker 4.4j).
NOT_COVERED = MappingProxyType(
    {
        "telemetry_ticks (TimescaleDB)": "keyed by home id, a separate database, no delete API; the table's own retention applies",
        "live snapshot (Redis)": "keyed by home id; expires on its own",
        "platform state (Redis: budgets, PII vault, locks)": "expires by TTL; holds no text beyond masked tokens",
    "semantic answer cache (Redis or process memory)": (
        "erased by user id when `semantic_cache` is passed (the API does, see `cache_for_erasure`); if the store cannot be "
        "reached the erasure fails before any row is deleted; otherwise every entry expires by AI_SEMANTIC_CACHE_TTL_SECONDS"
    ),
        "support requests sent while signed out": (
            "linked to no account (user_id is NULL), so an erasure by user id cannot find them; support deletes them by email on request"
        ),
        "shared knowledge documents the user uploaded as an administrator": "public documents, not personal data; the owner link is set to NULL by the database",
    }
)


@dataclass
class ErasureReport:
    """How many rows each step removed. Counts only, never content."""

    rows: dict[str, int] = field(default_factory=dict)
    checkpoint_threads: int = 0
    files: int = 0
    cache_scopes: int = 0  # semantic-cache buckets removed (doc 21)

    @property
    def total_rows(self) -> int:
        return sum(self.rows.values())


class CacheEraser(Protocol):
    async def erase_user(self, user_id: uuid.UUID) -> int: ...


class UserDataEraser:
    def __init__(
        self,
        db: AsyncSession,
        *,
        checkpoints: CheckpointerProvider | None = None,
        storage: DocumentStorage | None = None,
        memory: MemoryService | None = None,
        semantic_cache: CacheEraser | None = None,
    ) -> None:
        self._db = db
        self._checkpoints = checkpoints
        self._storage = storage
        self._memory = memory or MemoryService(db)
        self._semantic_cache = semantic_cache

    async def erase(self, user_id: uuid.UUID) -> ErasureReport:
        """Erase the user's data. The caller commits, and then deletes the account row (see the module docstring)."""
        report = ErasureReport()
        db = self._db

        conversations = list((await db.execute(select(AssistantConversation).where(AssistantConversation.user_id == user_id))).scalars())
        proposal_ids = list((await db.execute(select(ActionProposal.id).where(ActionProposal.user_id == user_id))).scalars())
        homes = list((await db.execute(select(SolarSystem.household_id, SolarSystem.id).where(SolarSystem.user_id == user_id))).all())
        home_ids = [household_id for household_id, _ in homes]
        system_ids = [system_id for _, system_id in homes]

        threads = [thread_id_for(row) for row in conversations] + proposal_ids
        if threads and self._checkpoints is not None:
            await self._checkpoints.delete_threads(threads)
        report.checkpoint_threads = len(threads) if self._checkpoints is not None else 0
        # Like the checkpoints: outside the transaction and before any row goes, so a failure leaves a retryable erasure.
        if self._semantic_cache is not None:
            report.cache_scopes = await self._semantic_cache.erase_user(user_id)

        report.rows["user_memory_items"] = await self._memory.erase_user(user_id)
        recommender = RecommendationService(db)
        report.rows["recommendations"] = await recommender.erase_user(user_id)
        report.rows["reports"] = await ReportService(db).erase_user(user_id)
        report.rows["automation_rule_defs"] = await self._delete(AutomationRuleDef, AutomationRuleDef.user_id == user_id)
        report.rows["automation_rules"] = await self._delete(AutomationRule, AutomationRule.user_id == user_id)
        report.rows["home_notifications"] = await self._delete(HomeNotification, HomeNotification.user_id == user_id)
        # The database cascades this from `users`, but SQLite and a partial erasure don't rely on that.
        report.rows["notification_preferences"] = await self._delete(
            NotificationPreference, NotificationPreference.user_id == user_id
        )
        report.rows["assistant_messages"] = await self._delete(AssistantMessage, AssistantMessage.user_id == user_id)
        report.rows["assistant_feedback"] = await self._delete(AssistantFeedback, AssistantFeedback.user_id == user_id)
        report.rows["assistant_conversations"] = await self._delete(AssistantConversation, AssistantConversation.user_id == user_id)
        report.rows["device_command_outbox"] = await self._delete(DeviceCommandOutbox, DeviceCommandOutbox.user_id == user_id)
        if home_ids:
            report.rows["device_overrides"] = await self._delete(DeviceOverride, DeviceOverride.household_id.in_(home_ids))
            report.rows["automation_home_settings"] = await self._delete(
                AutomationHomeSettings, AutomationHomeSettings.household_id.in_(home_ids)
            )
            report.rows["home_alert_states"] = await self._delete(HomeAlertState, HomeAlertState.household_id.in_(home_ids))
        report.rows["action_proposals"] = await self._delete(ActionProposal, ActionProposal.user_id == user_id)
        report.files = await self._erase_documents(user_id, report)
        if system_ids:
            for model in (BatteryConfig, GridConfig, TrackedAppliance):
                report.rows[model.__tablename__] = await self._delete(model, model.system_id.in_(system_ids))
        if home_ids:
            report.rows["home_data_connections"] = await self._delete(
                HomeDataConnection, HomeDataConnection.household_id.in_(home_ids)
            )
        report.rows["solar_systems"] = await self._delete(SolarSystem, SolarSystem.user_id == user_id)
        report.rows["support_requests"] = await self._delete(SupportRequest, SupportRequest.user_id == user_id)
        report.rows["mcp_tool_calls"] = await self._delete(McpToolCall, McpToolCall.user_id == user_id)
        user_grants = select(McpOAuthGrant.id).where(McpOAuthGrant.user_id == user_id)
        report.rows["mcp_oauth_refresh_tokens"] = await self._delete(
            McpOAuthRefreshToken, McpOAuthRefreshToken.grant_id.in_(user_grants)
        )
        report.rows["mcp_oauth_grants"] = await self._delete(McpOAuthGrant, McpOAuthGrant.user_id == user_id)

        logger.info("user data erased rows=%d checkpoint_threads=%d files=%d", report.total_rows, report.checkpoint_threads, report.files)
        return report

    async def _erase_documents(self, user_id: uuid.UUID, report: ErasureReport) -> int:
        """The user's private knowledge documents (bills, warranties), their chunks and extraction, and the stored files."""
        db = self._db
        docs = (
            await db.execute(
                select(KnowledgeDocument.id, KnowledgeDocument.storage_key).where(
                    KnowledgeDocument.scope == Scope.PRIVATE.value, KnowledgeDocument.owner_user_id == user_id
                )
            )
        ).all()
        ids = [doc_id for doc_id, _ in docs]
        if ids:
            report.rows["knowledge_chunks"] = await self._delete(KnowledgeChunk, KnowledgeChunk.document_id.in_(ids))
            report.rows["knowledge_reviews"] = await self._delete(KnowledgeReview, KnowledgeReview.document_id.in_(ids))
        report.rows["bill_extractions"] = await self._delete(
            BillExtraction, (BillExtraction.user_id == user_id) | (BillExtraction.document_id.in_(ids))
        )
        report.rows["knowledge_documents"] = await self._delete(KnowledgeDocument, KnowledgeDocument.id.in_(ids)) if ids else 0
        removed = 0
        if self._storage is not None:
            for _, key in docs:
                try:
                    self._storage.delete(key)
                    removed += 1
                except (OSError, ValueError):
                    logger.warning("stored document file could not be removed; remove it by hand")
        return removed

    async def _delete(self, model, condition) -> int:
        result = await self._db.execute(delete(model).where(condition).execution_options(synchronize_session=False))
        return int(result.rowcount or 0)


def default_storage() -> DocumentStorage:
    """The knowledge store the API uses (`KNOWLEDGE_STORAGE_DIR`)."""
    from app.core.config import settings

    return DocumentStorage(Path(settings.KNOWLEDGE_STORAGE_DIR))
