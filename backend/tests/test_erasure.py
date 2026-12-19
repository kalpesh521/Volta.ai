"""
Account erasure (tracker 4.4d): a deleted user leaves no row in any table the eraser lists, another user keeps every row,
every table in the schema that holds a user or home id has been decided on, and the retention hooks run from maintenance.
In-memory SQLite (and a recording stand-in for the checkpoint store), no model.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from app.agents_platform.agents.device_action.models import ActionAuditEvent, ActionProposal, DeviceCommandOutbox, DeviceOverride
from app.agents_platform.ambient.recommender.engine import recommend
from app.agents_platform.ambient.recommender.tables import RecommendationRow, RecommenderRun
from app.agents_platform.ambient.reporter.tables import ReportRow
from app.agents_platform.automation.models import AutomationHomeSettings, AutomationRuleDef
from app.agents_platform.automation.context import device_names
from app.agents_platform.automation.service import AutomationService
from app.agents_platform.conversations import AssistantConversation, ConversationRepository
from app.agents_platform.erasure import ERASED, KEPT, NOT_PERSONAL, UserDataEraser
from app.agents_platform.history.models import AssistantFeedback, AssistantMessage
from app.agents_platform.memory_store.models import UserMemoryItem
from app.agents_platform.memory_store.service import MemoryService
from app.connectors.models import HomeDataConnection
from app.core.database import Base
from app.mcp_server.audit import ToolCallRecord, ToolOutcome
from app.mcp_server.audit_models import McpToolCall
from app.mcp_server.oauth.models import McpOAuthClient, McpOAuthGrant, McpOAuthRefreshToken
from app.models.auth_provider import AuthProvider
from app.models.email_verification_token import EmailVerificationToken
from app.models.password_reset_token import PasswordResetToken
from app.models.refresh_token import RefreshToken
from app.models.user import User
from app.modules.assistant.notifications.models import HomeAlertState, HomeNotification, NotificationPreference
from app.modules.assistant.ops.models import AutomationRule
from app.modules.auth.repositories.password_reset_repository import PasswordResetRepository
from app.modules.auth.repositories.refresh_token_repository import RefreshTokenRepository
from app.modules.auth.repositories.user_repository import UserRepository
from app.modules.auth.service import AuthService
from app.modules.auth.token_service import TokenService
from app.modules.knowledge.models import BillExtraction, KnowledgeChunk, KnowledgeDocument, KnowledgeReview
from app.modules.knowledge.storage import DocumentStorage
from app.modules.onboarding.models import BatteryConfig, GridConfig, SolarSystem, TrackedAppliance
from app.modules.support.models import SupportRequest
from app.modules.support.service import new_reference
from tests.assistant_helpers import auth_headers
from tests.onboarding_helpers import complete_hybrid_onboarding
from tests.test_automation_service import CONTEXT, PROFILE, T0, heater_when_surplus
from tests.test_recommender_engine import inputs

NOW = datetime(2026, 11, 14, 16, 30, tzinfo=timezone.utc)


class RecordingCheckpoints:
    """Stands in for the checkpoint store: remembers which threads were asked to be deleted."""

    def __init__(self, *, fail: bool = False) -> None:
        self.deleted: list[str] = []
        self.fail = fail

    async def delete_threads(self, thread_ids: list[str]) -> None:
        if self.fail:
            raise RuntimeError("checkpoint store down")
        self.deleted.extend(thread_ids)


def doc_storage_files(storage: DocumentStorage) -> list[str]:
    return sorted(str(p.relative_to(storage.root)) for p in storage.root.rglob("*") if p.is_file())


class Person:
    """One user with a home and one row in every table the eraser is responsible for."""

    def __init__(self, user: User, household_id: str, system_id: uuid.UUID, key: str) -> None:
        self.user, self.household_id, self.system_id, self.key = user, household_id, system_id, key
        self.proposal_id = f"prop-{key}"
        self.doc_ids: list[uuid.UUID] = []
        self.conversation_id = ""


async def make_person(client, db, email: str, storage: DocumentStorage) -> Person:
    headers = await auth_headers(client, email)
    household_id = await complete_hybrid_onboarding(
        client, headers, appliances=[{"appliance_key": "fridge", "is_critical": True}, {"appliance_key": "heater", "is_critical": False}]
    )
    user = (await db.execute(select(User).where(User.email == email))).scalar_one()
    system = (await db.execute(select(SolarSystem).where(SolarSystem.household_id == household_id))).scalar_one()
    person = Person(user, household_id, system.id, uuid.uuid4().hex[:8])
    await populate(db, person, storage)
    return person


async def populate(db, p: Person, storage: DocumentStorage) -> None:
    uid, home = p.user.id, p.household_id
    await MemoryService(db).create(uid, home, "I run the washing machine after 11 am")
    items = list(recommend(inputs(now=NOW)).items)
    from app.agents_platform.ambient.common import HouseholdTarget
    from app.agents_platform.ambient.recommender.service import RecommendationService
    from app.agents_platform.budgets.tiers import Tier

    await RecommendationService(db, clock=lambda: NOW).record_run(HouseholdTarget(uid, home, Tier.PLUS), "2026-11-14", items, {}, outcome="generated")
    db.add(
        ReportRow(
            user_id=uid, household_id=home, period_kind="weekly", period_key="2026-W46", period_start=date(2026, 11, 9),
            period_end=date(2026, 11, 15), timezone="Asia/Kolkata", body_json="{}", html="<p>x</p>", plain_text="x", created_at=NOW,
        )
    )
    await AutomationService(db, max_rules=10, max_pending=5, clock=lambda: T0).propose(
        user_id=uid, household_id=home, raw=heater_when_surplus(), context=CONTEXT, device_names=device_names(PROFILE)
    )
    db.add(AutomationRule(user_id=uid, household_id=home, name="old rule", device="water_heater", command="on", mode="surplus"))
    db.add(HomeNotification(user_id=uid, household_id=home, kind="battery_low", title="Battery low", body="Battery is at 15%"))
    ref = await ConversationRepository(db).open(None, user_id=uid, household_id=home)
    p.conversation_id = ref.id
    db.add(
        AssistantMessage(
            conversation_id=ref.id, user_id=uid, household_id=home, question="how much solar today?", answer_json="{}", route="v2", confidence="high"
        )
    )
    db.add(AssistantFeedback(conversation_id=ref.id, user_id=uid, message_id=f"msg-{p.key}", rating="down", reason="too_long"))
    db.add(HomeAlertState(household_id=home, state={"low_battery": {"armed": False}}))
    db.add(NotificationPreference(user_id=uid, categories={"updates": {"in_app": True, "email": False}}, quiet_start="22:00", quiet_end="07:00"))
    db.add(AutomationHomeSettings(household_id=home, paused=True, paused_at=NOW))
    db.add(HomeDataConnection(household_id=home, provider="webhook", webhook_token_hash=uuid.uuid4().hex * 2))
    db.add(DeviceCommandOutbox(command_id=f"cmd-{p.key}", household_id=home, user_id=uid, payload_json="{}"))
    db.add(DeviceOverride(household_id=home, device="water_heater", command="on", command_id=f"cmd-{p.key}", proposal_id=p.proposal_id))
    db.add(ActionProposal(id=p.proposal_id, user_id=uid, household_id=home, question="Run the water heater now.", status="queued"))
    db.add(ActionAuditEvent(proposal_id=p.proposal_id, user_id=uid, household_id=home, event="queued"))
    doc_id = uuid.uuid4()
    p.doc_ids.append(doc_id)
    key = f"private/{uid}/{doc_id}.pdf"
    storage.save(key, b"%PDF bill")
    db.add(
        KnowledgeDocument(
            id=doc_id, scope="private", doc_type="electricity_bill", status="published", owner_user_id=uid, household_id=home,
            title="My bill", original_filename="bill.pdf", media_type="application/pdf", storage_key=key, sha256=uuid.uuid4().hex * 2,
            byte_size=9, version_group_id=uuid.uuid4(), version_number=1, embedding_model="test",
        )
    )
    await db.flush()
    db.add(KnowledgeChunk(document_id=doc_id, chunk_index=0, content="Units 300", content_hash="h", embedding_json="[]"))
    db.add(KnowledgeReview(document_id=doc_id, decision="published"))
    db.add(BillExtraction(document_id=doc_id, user_id=uid))
    db.add(AuthProvider(user_id=uid, provider="google", provider_user_id=f"sub-{p.key}"))
    db.add(RefreshToken(user_id=uid, token_hash=uuid.uuid4().hex * 2, expires_at=NOW + timedelta(days=1)))
    db.add(PasswordResetToken(user_id=uid, token_hash=uuid.uuid4().hex * 2, expires_at=NOW + timedelta(days=1)))
    db.add(EmailVerificationToken(user_id=uid, token_hash=uuid.uuid4().hex * 2, expires_at=NOW + timedelta(days=1)))
    db.add(SupportRequest(reference=new_reference(), user_id=uid, name="T", email=p.user.email, topic="general", subject="Help", message="Please help with my bill."))
    db.add(
        ToolCallRecord.from_call(
            created_at=NOW, user_id=uid, household_id=home, client_id="claude-desktop", client_name=None, token_id=f"jti-{p.key}",
            tool="search_knowledge", outcome=ToolOutcome.OK, error_code=None, duration_ms=12, arguments={"query": "my bill"},
        ).to_row()
    )
    oauth_client = McpOAuthClient(
        client_id=f"client-{p.key}", client_name="Claude", redirect_uris=["http://127.0.0.1:1/cb"],
        grant_types=["authorization_code", "refresh_token"], scope="energy:read", token_endpoint_auth_method="none",
    )
    grant = McpOAuthGrant(id=uuid.uuid4(), user_id=uid, household_id=home, client_id=oauth_client.client_id, scopes="energy:read")
    db.add(oauth_client)
    db.add(grant)
    db.add(McpOAuthRefreshToken(grant_id=grant.id, token_hash=uuid.uuid4().hex * 2, expires_at=NOW + timedelta(days=1)))
    await db.flush()


def owned(p: Person) -> dict[str, tuple]:
    """For every table in ERASED, the model and the condition that selects this person's rows."""
    uid, home = p.user.id, [p.household_id]
    return {
        "user_memory_items": (UserMemoryItem, UserMemoryItem.user_id == uid),
        "recommendations": (RecommendationRow, RecommendationRow.user_id == uid),
        "recommender_runs": (RecommenderRun, RecommenderRun.user_id == uid),
        "reports": (ReportRow, ReportRow.user_id == uid),
        "automation_rule_defs": (AutomationRuleDef, AutomationRuleDef.user_id == uid),
        "automation_rules": (AutomationRule, AutomationRule.user_id == uid),
        "home_notifications": (HomeNotification, HomeNotification.user_id == uid),
        "home_alert_states": (HomeAlertState, HomeAlertState.household_id.in_(home)),
        "notification_preferences": (NotificationPreference, NotificationPreference.user_id == uid),
        "assistant_feedback": (AssistantFeedback, AssistantFeedback.user_id == uid),
        "automation_home_settings": (AutomationHomeSettings, AutomationHomeSettings.household_id.in_(home)),
        "home_data_connections": (HomeDataConnection, HomeDataConnection.household_id.in_(home)),
        "assistant_conversations": (AssistantConversation, AssistantConversation.user_id == uid),
        "assistant_messages": (AssistantMessage, AssistantMessage.user_id == uid),
        "device_command_outbox": (DeviceCommandOutbox, DeviceCommandOutbox.user_id == uid),
        "device_overrides": (DeviceOverride, DeviceOverride.household_id.in_(home)),
        "action_proposals": (ActionProposal, ActionProposal.user_id == uid),
        "knowledge_documents": (KnowledgeDocument, KnowledgeDocument.id.in_(p.doc_ids)),
        "knowledge_chunks": (KnowledgeChunk, KnowledgeChunk.document_id.in_(p.doc_ids)),
        "knowledge_reviews": (KnowledgeReview, KnowledgeReview.document_id.in_(p.doc_ids)),
        "bill_extractions": (BillExtraction, BillExtraction.user_id == uid),
        "solar_systems": (SolarSystem, SolarSystem.user_id == uid),
        "battery_configs": (BatteryConfig, BatteryConfig.system_id == p.system_id),
        "grid_configs": (GridConfig, GridConfig.system_id == p.system_id),
        "tracked_appliances": (TrackedAppliance, TrackedAppliance.system_id == p.system_id),
        "support_requests": (SupportRequest, SupportRequest.user_id == uid),
        "mcp_tool_calls": (McpToolCall, McpToolCall.user_id == uid),
        "mcp_oauth_grants": (McpOAuthGrant, McpOAuthGrant.user_id == uid),
        "mcp_oauth_refresh_tokens": (
            McpOAuthRefreshToken,
            McpOAuthRefreshToken.grant_id.in_(select(McpOAuthGrant.id).where(McpOAuthGrant.user_id == uid)),
        ),
        "auth_providers": (AuthProvider, AuthProvider.user_id == uid),
        "refresh_tokens": (RefreshToken, RefreshToken.user_id == uid),
        "password_reset_tokens": (PasswordResetToken, PasswordResetToken.user_id == uid),
        "email_verification_tokens": (EmailVerificationToken, EmailVerificationToken.user_id == uid),
        "users": (User, User.id == uid),
    }


async def counts(db, p: Person) -> dict[str, int]:
    out = {}
    for table, (model, condition) in owned(p).items():
        out[table] = (await db.execute(select(func.count()).select_from(model).where(condition))).scalar_one()
    return out


def auth_service(db, eraser: UserDataEraser) -> AuthService:
    return AuthService(
        UserRepository(db),
        TokenService(RefreshTokenRepository(db)),
        PasswordResetRepository(db),
        erase_user_data=eraser.erase,
    )


@pytest.fixture
def storage(tmp_path) -> DocumentStorage:
    return DocumentStorage(tmp_path / "docs")


# ------------------------------------------------------------------------------------- the erasure itself


async def test_a_deleted_user_leaves_no_row_in_any_listed_table_and_another_user_keeps_all_of_theirs(client, db_session, storage):
    doomed = await make_person(client, db_session, "erase-doomed@example.com", storage)
    kept = await make_person(client, db_session, "erase-kept@example.com", storage)
    before_doomed, before_kept = await counts(db_session, doomed), await counts(db_session, kept)
    assert set(before_doomed) == ERASED, "the helper covers exactly the tables the eraser promises"
    assert all(n > 0 for n in before_doomed.values()), f"every table has a row to erase, or this test proves nothing: {before_doomed}"
    checkpoints = RecordingCheckpoints()
    eraser = UserDataEraser(db_session, checkpoints=checkpoints, storage=storage)

    assert await auth_service(db_session, eraser).delete_account(doomed.user.id) is True

    after_doomed = await counts(db_session, doomed)
    assert after_doomed == {table: 0 for table in ERASED}, after_doomed
    assert await counts(db_session, kept) == before_kept, "the other user's rows are untouched"
    assert await UserRepository(db_session).get_by_id(kept.user.id) is not None


async def test_checkpoints_of_conversations_and_proposals_go_first_and_only_the_users_own(client, db_session, storage):
    doomed = await make_person(client, db_session, "erase-threads@example.com", storage)
    other = await make_person(client, db_session, "erase-threads-other@example.com", storage)
    checkpoints = RecordingCheckpoints()

    await auth_service(db_session, UserDataEraser(db_session, checkpoints=checkpoints, storage=storage)).delete_account(doomed.user.id)

    assert sorted(checkpoints.deleted) == sorted(
        [f"chat:{doomed.user.id}:{doomed.household_id}:{doomed.conversation_id}", doomed.proposal_id]
    )
    assert all(str(other.user.id) not in t and other.proposal_id != t for t in checkpoints.deleted)


async def test_a_failing_checkpoint_deletion_stops_everything_and_keeps_the_account_whole(client, db_session, storage):
    doomed = await make_person(client, db_session, "erase-fail@example.com", storage)
    before = await counts(db_session, doomed)
    eraser = UserDataEraser(db_session, checkpoints=RecordingCheckpoints(fail=True), storage=storage)

    with pytest.raises(RuntimeError):
        await auth_service(db_session, eraser).delete_account(doomed.user.id)

    assert await counts(db_session, doomed) == before, "nothing was deleted, so the erasure can simply be retried"
    assert len(doc_storage_files(storage)) >= 1


async def test_the_stored_files_of_the_users_private_documents_are_removed_and_other_files_are_not(client, db_session, storage):
    doomed = await make_person(client, db_session, "erase-files@example.com", storage)
    other = await make_person(client, db_session, "erase-files-other@example.com", storage)
    assert len(doc_storage_files(storage)) == 2

    report = await UserDataEraser(db_session, checkpoints=RecordingCheckpoints(), storage=storage).erase(doomed.user.id)

    assert report.files == 1
    assert doc_storage_files(storage) == [f"private/{other.user.id}/{other.doc_ids[0]}.pdf"]


async def test_shared_documents_the_user_owns_are_not_erased(client, db_session, storage):
    doomed = await make_person(client, db_session, "erase-shared@example.com", storage)
    shared_id = uuid.uuid4()
    db_session.add(
        KnowledgeDocument(
            id=shared_id, scope="shared", doc_type="tariff", status="published", owner_user_id=doomed.user.id, household_id=None,
            title="Tariff order", original_filename="t.pdf", media_type="application/pdf", storage_key="shared/t.pdf",
            sha256=uuid.uuid4().hex * 2, byte_size=1, version_group_id=uuid.uuid4(), version_number=1, embedding_model="test",
        )
    )
    await db_session.flush()

    await UserDataEraser(db_session, checkpoints=RecordingCheckpoints(), storage=storage).erase(doomed.user.id)

    assert await db_session.get(KnowledgeDocument, shared_id) is not None, "public documents are not personal data"


async def test_the_audit_trail_of_device_commands_is_kept_on_purpose(client, db_session, storage):
    doomed = await make_person(client, db_session, "erase-audit@example.com", storage)

    await UserDataEraser(db_session, checkpoints=RecordingCheckpoints(), storage=storage).erase(doomed.user.id)

    kept = (await db_session.execute(select(func.count()).select_from(ActionAuditEvent).where(ActionAuditEvent.user_id == doomed.user.id))).scalar_one()
    assert kept == 1 and "action_audit_events" in KEPT and KEPT["action_audit_events"]


async def test_erasing_a_user_with_nothing_stored_is_a_no_op(db_session, storage):
    user = User(email=f"{uuid.uuid4().hex}@example.com", name="T", hashed_password=None)
    db_session.add(user)
    await db_session.flush()

    report = await UserDataEraser(db_session, checkpoints=RecordingCheckpoints(), storage=storage).erase(user.id)

    assert report.total_rows == 0 and report.checkpoint_threads == 0 and report.files == 0


async def test_erasure_without_a_checkpoint_store_or_file_store_still_erases_the_rows(client, db_session, tmp_path):
    storage = DocumentStorage(tmp_path / "docs")
    doomed = await make_person(client, db_session, "erase-bare@example.com", storage)

    await UserDataEraser(db_session).erase(doomed.user.id)

    remaining = await counts(db_session, doomed)
    assert {t: n for t, n in remaining.items() if t not in {"users", "auth_providers", "refresh_tokens", "password_reset_tokens", "email_verification_tokens"}} == {
        t: 0 for t in ERASED if t not in {"users", "auth_providers", "refresh_tokens", "password_reset_tokens", "email_verification_tokens"}
    }


async def test_the_auth_service_the_app_builds_uses_the_real_eraser(client, db_session):
    from app.modules.auth.deps import get_auth_service

    service = get_auth_service(
        UserRepository(db_session), TokenService(RefreshTokenRepository(db_session)), PasswordResetRepository(db_session), db_session
    )
    assert service.erase_user_data is not None and isinstance(service.erase_user_data.__self__, UserDataEraser)


# --------------------------------------------------------------------- nothing slips through a new table


def _holds_user_or_home_data(table) -> bool:
    return any(name in table.c for name in ("user_id", "owner_user_id", "household_id", "reviewer_id"))


def test_every_table_with_a_user_or_home_id_has_been_decided_on():
    """
    Adding a table that holds a user id or a home id fails this test until someone lists it in `ERASED`, `KEPT` or
    `NOT_PERSONAL` in `agents_platform/erasure.py` (and erases it). That is the point: deleting an account must not
    silently skip a new store.
    """
    import importlib

    importlib.import_module("main")  # imports every model

    decided = ERASED | set(KEPT) | set(NOT_PERSONAL)
    undecided = sorted(t.name for t in Base.metadata.sorted_tables if _holds_user_or_home_data(t) and t.name not in decided)
    assert undecided == [], f"decide what deleting an account does to these tables, then list them in agents_platform/erasure.py: {undecided}"
    stale = sorted(name for name in decided if name not in Base.metadata.tables)
    assert stale == [], f"listed but no longer a table: {stale}"
    assert not (ERASED & set(KEPT)), "a table is either erased or kept"


def test_the_decisions_are_explained():
    assert all(len(reason) > 40 for reason in KEPT.values())


# ------------------------------------------------------------------------- retention from the maintenance sweep


async def _aged(db, user: User, home: str, *, days: int, run_key: str) -> None:
    from app.agents_platform.ambient.common import HouseholdTarget
    from app.agents_platform.ambient.recommender.service import RecommendationService
    from app.agents_platform.budgets.tiers import Tier

    stamp = NOW - timedelta(days=days)
    items = list(recommend(inputs(now=stamp)).items)
    await RecommendationService(db, clock=lambda: stamp).record_run(HouseholdTarget(user.id, home, Tier.PLUS), run_key, items, {}, outcome="generated")
    db.add(
        ReportRow(
            user_id=user.id, household_id=home, period_kind="weekly", period_key=run_key[:10], period_start=date(2026, 1, 1) + timedelta(days=days),
            period_end=date(2026, 1, 7) + timedelta(days=days), timezone="Asia/Kolkata", body_json="{}", html="x", plain_text="x", created_at=stamp,
        )
    )
    await db.flush()


async def test_the_maintenance_sweep_applies_both_retention_windows(db_session, caplog):
    from app.agents_platform.maintenance import purge_ambient
    from app.ai.config import AISettings

    user = User(email=f"{uuid.uuid4().hex}@example.com", name="T", hashed_password=None)
    db_session.add(user)
    await db_session.flush()
    await _aged(db_session, user, "home_a", days=100, run_key="2026-08-06")  # past 90 days (recommendations) and within 400 (reports)
    await _aged(db_session, user, "home_b", days=500, run_key="2025-07-04")  # past both
    await _aged(db_session, user, "home_c", days=1, run_key="2026-11-13")  # within both
    config = AISettings(_env_file=None, AI_RECOMMENDER_RETENTION_DAYS=90, AI_REPORTS_RETENTION_DAYS=400)

    with caplog.at_level("INFO", logger="volta.agents.maintenance"):
        recs, runs, reports = await purge_ambient(db_session, config, now=NOW)

    homes_with_recs = set((await db_session.execute(select(RecommendationRow.household_id))).scalars())
    homes_with_runs = set((await db_session.execute(select(RecommenderRun.household_id))).scalars())
    homes_with_reports = set((await db_session.execute(select(ReportRow.household_id))).scalars())
    assert homes_with_recs == homes_with_runs == {"home_c"}
    assert homes_with_reports == {"home_a", "home_c"}, "reports have their own, longer window"
    assert recs > 0 and runs == 2 and reports == 1
    assert "ambient purge" in caplog.text


async def test_the_maintenance_run_includes_the_ambient_purge_in_the_same_transaction(db_session, monkeypatch):
    from app.agents_platform import maintenance

    committed: list[bool] = []
    calls: list[str] = []

    class Session:
        async def __aenter__(self):
            return db_session

        async def __aexit__(self, *exc):
            return False

    class FakeProvider:
        async def start(self): ...
        async def stop(self): ...
        async def delete_threads(self, ids): ...

    async def commit():
        committed.append(True)

    async def fake_purge(db, config, *, now=None):
        calls.append("ambient")
        assert committed == [], "the purge runs before the commit"
        return 0, 0, 0

    monkeypatch.setattr(maintenance, "AsyncSessionLocal", lambda: Session())
    monkeypatch.setattr(maintenance, "CheckpointerProvider", FakeProvider)
    monkeypatch.setattr(maintenance, "purge_ambient", fake_purge)
    monkeypatch.setattr(db_session, "commit", commit)

    await maintenance._run()

    assert calls == ["ambient"] and committed == [True]
