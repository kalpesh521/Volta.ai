"""
"Download my data": everything the platform stores for one user, as one JSON document (GET /auth/me/export).

The export mirrors the erasure (`agents_platform/erasure.py`): every table an account deletion empties is either exported
here (`EXPORTED`, with the section it lands in) or left out on purpose (`NOT_EXPORTED`, with the reason).
`test_account_api.py` checks that the two together are exactly `ERASED`, so a new table cannot join the erasure without
someone deciding what the export does with it.

Rows are serialised column by column, without secrets (password and token hashes), internal storage keys or search
embeddings. Columns that hold JSON as text (`*_json`) are decoded so the file reads as plain nested JSON.
"""
from __future__ import annotations

import json
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from enum import Enum
from types import MappingProxyType
from typing import Any

from sqlalchemy import inspect, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents_platform.agents.device_action.models import ActionProposal
from app.agents_platform.ambient.recommender.tables import RecommendationRow
from app.agents_platform.ambient.reporter.tables import ReportRow
from app.agents_platform.budgets.tiers import tiers_enabled
from app.agents_platform.automation.models import AutomationHomeSettings, AutomationRuleDef
from app.agents_platform.conversations import AssistantConversation
from app.agents_platform.history.models import AssistantFeedback, AssistantMessage
from app.agents_platform.memory_store.models import UserMemoryItem
from app.ai.config import ai_settings
from app.mcp_server.audit_models import McpToolCall
from app.mcp_server.oauth.models import McpOAuthClient, McpOAuthGrant
from app.models.auth_provider import AuthProvider
from app.models.user import User
from app.modules.assistant.notifications.models import HomeNotification, NotificationPreference
from app.modules.assistant.ops.models import AutomationRule
from app.modules.knowledge.enums import Scope
from app.modules.knowledge.models import BillExtraction, KnowledgeDocument
from app.modules.onboarding.models import BatteryConfig, GridConfig, SolarSystem, TrackedAppliance
from app.modules.support.models import SupportRequest

EXPORT_FORMAT = "volta-export/1"

# Erased table -> where its rows appear in the export.
EXPORTED: MappingProxyType[str, str] = MappingProxyType(
    {
        "users": "profile",
        "auth_providers": "profile.sign_in_methods",
        "solar_systems": "homes",
        "battery_configs": "homes[].battery",
        "grid_configs": "homes[].grid (tariff and DISCOM)",
        "tracked_appliances": "homes[].appliances",
        "user_memory_items": "memory",
        "assistant_conversations": "conversations",
        "assistant_messages": "conversations[].messages",
        "assistant_feedback": "conversations[].feedback",
        "notification_preferences": "notification_preferences (channels by category, quiet hours)",
        "knowledge_documents": "documents (metadata only)",
        "bill_extractions": "documents[].bill_extraction",
        "automation_rule_defs": "automations.rules",
        "automation_rules": "automations.legacy_rules",
        "automation_home_settings": "homes[].automation_settings",
        "recommendations": "recommendations",
        "reports": "reports",
        "home_notifications": "notifications",
        "action_proposals": "device_actions",
        "support_requests": "support_requests",
        "mcp_tool_calls": "ai_client_activity (tool calls by connected AI apps; argument keys and digest, never the arguments)",
        "mcp_oauth_grants": "ai_app_connections (connected AI apps: app name, home, approved scopes, dates)",
    }
)

# Erased tables deliberately left out of the export, and why.
NOT_EXPORTED: MappingProxyType[str, str] = MappingProxyType(
    {
        "refresh_tokens": "session secrets (hashed); exporting them helps no one and could help an attacker",
        "mcp_oauth_refresh_tokens": "AI-app session secrets (hashed); each connection is listed in ai_app_connections",
        "password_reset_tokens": "one-time secrets (hashed)",
        "email_verification_tokens": "one-time secrets (hashed)",
        "knowledge_chunks": "search index derived from the uploaded document; the document itself is listed",
        "knowledge_reviews": "internal moderation records of the document, no personal content",
        "recommender_runs": "internal markers of when recommendations were generated; the recommendations are exported",
        "device_command_outbox": "internal delivery queue of device commands; each command is in device_actions",
        "device_overrides": "internal state of the virtual devices; the commands that caused it are in device_actions",
        "home_data_connections": (
            "the home's inverter connection holds vendor credentials and a webhook token digest (secrets); which provider "
            "is connected and its status are shown in the app"
        ),
        "home_alert_states": (
            "the alert engine's internal timers (how long a condition has held, cooldowns); the alerts it raised are in "
            "notifications"
        ),
    }
)

# Never exported, whatever the table.
_SECRET_COLUMNS = frozenset(
    {"hashed_password", "token_hash", "storage_key", "embedding", "embedding_json", "embedding_model", "text_hash", "content_hash"}
)
# Redundant inside the user's own export.
_NOISE_COLUMNS = frozenset({"user_id", "owner_user_id"})


def _value(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, Enum):
        return value.value
    return value


def row_to_dict(row: Any, *, drop: frozenset[str] = frozenset()) -> dict[str, Any]:
    """One ORM row as plain JSON values, minus secrets; `*_json` text columns are decoded into nested JSON."""
    out: dict[str, Any] = {}
    for column in inspect(type(row)).column_attrs:
        key = column.key
        if key in _SECRET_COLUMNS or key in _NOISE_COLUMNS or key in drop:
            continue
        value = getattr(row, key)
        if key.endswith("_json") and isinstance(value, str):
            try:
                out[key.removesuffix("_json")] = json.loads(value)
                continue
            except ValueError:
                pass
        out[key] = _value(value)
    return out


class UserDataExporter:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def _rows(self, model, *conditions, order_by=None) -> list[Any]:
        stmt = select(model).where(*conditions)
        if order_by is not None:
            stmt = stmt.order_by(order_by)
        return list((await self._db.execute(stmt)).scalars())

    async def export(self, user: User) -> dict[str, Any]:
        uid = user.id
        return {
            "format": EXPORT_FORMAT,
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "profile": await self._profile(user),
            "notification_preferences": await self._notification_preferences(user),
            "homes": await self._homes(uid),
            "memory": [row_to_dict(r) for r in await self._rows(UserMemoryItem, UserMemoryItem.user_id == uid, order_by=UserMemoryItem.created_at)],
            "conversations": await self._conversations(uid),
            "documents": await self._documents(uid),
            "automations": {
                "rules": [row_to_dict(r) for r in await self._rows(AutomationRuleDef, AutomationRuleDef.user_id == uid)],
                "legacy_rules": [row_to_dict(r) for r in await self._rows(AutomationRule, AutomationRule.user_id == uid)],
            },
            "recommendations": [row_to_dict(r) for r in await self._rows(RecommendationRow, RecommendationRow.user_id == uid)],
            "reports": [row_to_dict(r) for r in await self._rows(ReportRow, ReportRow.user_id == uid)],
            "notifications": [row_to_dict(r) for r in await self._rows(HomeNotification, HomeNotification.user_id == uid)],
            "device_actions": [row_to_dict(r) for r in await self._rows(ActionProposal, ActionProposal.user_id == uid)],
            "support_requests": [row_to_dict(r) for r in await self._rows(SupportRequest, SupportRequest.user_id == uid)],
            "ai_client_activity": [
                row_to_dict(r) for r in await self._rows(McpToolCall, McpToolCall.user_id == uid, order_by=McpToolCall.created_at)
            ],
            "ai_app_connections": await self._ai_app_connections(uid),
        }

    async def _ai_app_connections(self, uid: uuid.UUID) -> list[dict[str, Any]]:
        """Each AI app connection with the app's self-declared name; no token material exists on these rows."""
        rows = await self._db.execute(
            select(McpOAuthGrant, McpOAuthClient.client_name)
            .join(McpOAuthClient, McpOAuthClient.client_id == McpOAuthGrant.client_id)
            .where(McpOAuthGrant.user_id == uid)
            .order_by(McpOAuthGrant.created_at)
        )
        return [{**row_to_dict(grant), "client_name": client_name} for grant, client_name in rows.all()]

    async def _profile(self, user: User) -> dict[str, Any]:
        providers = await self._rows(AuthProvider, AuthProvider.user_id == user.id)
        # The plan tier stays in the database but is not shown while plan tiers are switched off (PLAN_TIERS_ENABLED).
        hidden = frozenset({"is_admin"}) if tiers_enabled(ai_settings) else frozenset({"is_admin", "plan_tier"})
        profile = row_to_dict(user, drop=hidden)
        profile["email_verified"] = user.email_verified
        profile["sign_in_methods"] = (["password"] if user.hashed_password else []) + sorted(p.provider for p in providers)
        return profile

    async def _notification_preferences(self, user: User) -> dict[str, Any]:
        stored = await self._rows(NotificationPreference, NotificationPreference.user_id == user.id)
        prefs: dict[str, Any] = {"email_reports": user.email_reports_enabled}
        if stored:
            prefs.update(row_to_dict(stored[0]))
        return prefs

    async def _homes(self, uid: uuid.UUID) -> list[dict[str, Any]]:
        homes = []
        for system in await self._rows(SolarSystem, SolarSystem.user_id == uid, order_by=SolarSystem.created_at):
            battery = await self._rows(BatteryConfig, BatteryConfig.system_id == system.id)
            grid = await self._rows(GridConfig, GridConfig.system_id == system.id)
            settings = await self._rows(AutomationHomeSettings, AutomationHomeSettings.household_id == system.household_id)
            home = row_to_dict(system)
            home["battery"] = row_to_dict(battery[0]) if battery else None
            home["grid"] = row_to_dict(grid[0]) if grid else None
            home["appliances"] = [row_to_dict(a) for a in await self._rows(TrackedAppliance, TrackedAppliance.system_id == system.id)]
            home["automation_settings"] = row_to_dict(settings[0]) if settings else None
            homes.append(home)
        return homes

    async def _conversations(self, uid: uuid.UUID) -> list[dict[str, Any]]:
        messages: dict[str, list[dict[str, Any]]] = {}
        for message in await self._rows(AssistantMessage, AssistantMessage.user_id == uid, order_by=AssistantMessage.created_at):
            messages.setdefault(message.conversation_id, []).append(row_to_dict(message))
        feedback: dict[str, list[dict[str, Any]]] = {}
        for item in await self._rows(AssistantFeedback, AssistantFeedback.user_id == uid, order_by=AssistantFeedback.created_at):
            feedback.setdefault(item.conversation_id, []).append(row_to_dict(item))
        out = []
        for conversation in await self._rows(AssistantConversation, AssistantConversation.user_id == uid, order_by=AssistantConversation.created_at):
            row = row_to_dict(conversation)
            row["messages"] = messages.get(conversation.id, [])
            row["feedback"] = feedback.get(conversation.id, [])
            out.append(row)
        return out

    async def _documents(self, uid: uuid.UUID) -> list[dict[str, Any]]:
        extractions = await self._rows(BillExtraction, BillExtraction.user_id == uid)
        by_document = {e.document_id: row_to_dict(e) for e in extractions}
        docs = await self._rows(
            KnowledgeDocument, KnowledgeDocument.scope == Scope.PRIVATE.value, KnowledgeDocument.owner_user_id == uid,
            order_by=KnowledgeDocument.created_at,
        )
        out = []
        for doc in docs:
            row = row_to_dict(doc)
            row["bill_extraction"] = by_document.get(doc.id)
            out.append(row)
        return out
