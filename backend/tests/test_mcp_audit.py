"""The MCP tool-call audit: one row, span and log line per call; privacy; fail-open; own transaction; activity API; retention."""
from __future__ import annotations

import io
import json
import logging
import uuid
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

import importlib.util
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.config import Config
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import StatusCode
from prometheus_client import REGISTRY
from sqlalchemy import func, select

from app.agents_platform.agents.device_action.models import ActionAuditEvent
from app.agents_platform.erasure import UserDataEraser
from app.agents_platform.maintenance import purge_mcp_audit
from app.core.database import get_db
from app.core.exceptions import register_exception_handlers
from app.core.logging_config import CorrelationFilter, JsonFormatter
from app.core.security import create_access_token
from app.mcp_server.audit import (
    ACTIVITY_LIMIT_MAX,
    SqlToolCallAuditWriter,
    ToolCallRecord,
    ToolErrorCode,
    ToolOutcome,
    digest_arguments,
    purge_expired_tool_calls,
)
from app.mcp_server.audit_models import McpToolCall
from app.mcp_server.contracts import ALL_SCOPES, SCOPE_ENERGY_READ, Principal
from app.mcp_server.lifecycle import ToolFailure
from app.mcp_server.router import router as mcp_router
from app.mcp_server.tools import PROPOSE_DEVICE_ACTION, SEARCH_KNOWLEDGE
from app.models.user import User
from app.modules.assistant.tools.registry import ToolName
from app.modules.auth.export import UserDataExporter
from app.modules.onboarding.models import SolarSystem
from tests.test_mcp_tools import POISON, POISON_DOC, DownLedger, Harness, _home, _passage, _principal

PRIVATE_QUERY = "electricity bill for account 99887766 at flat 12B, Rose Villa"
PROFILE = ToolName.HOUSEHOLD_PROFILE.value
NOW = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)
BACKEND = Path(__file__).resolve().parent.parent
MIGRATION = BACKEND / "alembic" / "versions" / "2026121903_mcp_tool_call_audit.py"


# --- helpers ----------------------------------------------------------------------------------------------------------


class RecordingWriter:
    def __init__(self) -> None:
        self.records: list[ToolCallRecord] = []

    async def write(self, record: ToolCallRecord) -> None:
        self.records.append(record)


class FailingWriter:
    async def write(self, record: ToolCallRecord) -> None:
        raise RuntimeError("audit database unavailable")


class DenyAll:
    async def allow(self, principal: Principal) -> bool:
        return False


def stepping_clock(*readings: float) -> Callable[[], float]:
    values: Iterator[float] = iter(readings)
    return lambda: next(values)


def savepoint_scope(db_session):
    """A unit of work like production's: commits (releases) on a clean exit, rolls back on an error."""

    @asynccontextmanager
    async def scope() -> AsyncIterator[Any]:
        async with db_session.begin_nested():
            yield db_session

    return scope


async def audit_rows(db_session, tool: str | None = None) -> list[McpToolCall]:
    stmt = select(McpToolCall).order_by(McpToolCall.created_at)
    if tool is not None:
        stmt = stmt.where(McpToolCall.tool == tool)
    return list((await db_session.execute(stmt)).scalars())


def failures() -> float:
    return REGISTRY.get_sample_value("volta_mcp_audit_write_failures_total") or 0.0


def calls(tool: str, outcome: str) -> float:
    return REGISTRY.get_sample_value("volta_mcp_tool_calls_total", {"tool": tool, "outcome": outcome}) or 0.0


@pytest.fixture
async def home(db_session) -> SolarSystem:
    return await _home(db_session, email=f"audit-{uuid.uuid4().hex[:8]}@example.com")


@pytest.fixture
def harness(db_session, home) -> Harness:
    return Harness(db_session, _principal(home))


@pytest.fixture
def spans() -> InMemorySpanExporter:
    return InMemorySpanExporter()


@pytest.fixture
def tracer(spans):
    provider = TracerProvider()  # a local provider: no global tracer state is changed
    provider.add_span_processor(SimpleSpanProcessor(spans))
    return provider.get_tracer("test")


# --- one row per call, for every outcome -------------------------------------------------------------------------------


async def _ok(h: Harness) -> tuple[str, dict[str, Any]]:
    await h.tools().read(ToolName.HOUSEHOLD_PROFILE)
    return PROFILE, {}


async def _warned(h: Harness) -> tuple[str, dict[str, Any]]:
    args = {"request": "turn on the AC", "context_id": "conv-w"}
    await h.tools(ledger=DownLedger()).propose_device_action(**args)
    return PROPOSE_DEVICE_ACTION, args


async def _blocked(h: Harness) -> tuple[str, dict[str, Any]]:
    h.knowledge.passages = [_passage(POISON_DOC, POISON, "Inverter manual")]
    await h.tools().search_knowledge("inverter settings", "conv-b")
    args = {"request": "turn on the AC", "context_id": "conv-b"}
    await h.tools().propose_device_action(**args)
    return PROPOSE_DEVICE_ACTION, args


async def _denied(h: Harness) -> tuple[str, dict[str, Any]]:
    h.principal = replace(h.principal, scopes=frozenset(ALL_SCOPES - {SCOPE_ENERGY_READ}))
    with pytest.raises(ToolFailure):
        await h.tools().read(ToolName.HOUSEHOLD_PROFILE)
    return PROFILE, {}


async def _rate_limited(h: Harness) -> tuple[str, dict[str, Any]]:
    with pytest.raises(ToolFailure):
        await h.tools(rate_limiter=DenyAll()).read(ToolName.HOUSEHOLD_PROFILE)
    return PROFILE, {}


async def _tool_error(h: Harness) -> tuple[str, dict[str, Any]]:
    with pytest.raises(ToolFailure):
        await h.tools().read(ToolName.DAILY_ENERGY_SUMMARY, date="2026-02-30")
    return ToolName.DAILY_ENERGY_SUMMARY.value, {"date": "2026-02-30"}


async def _error(h: Harness) -> tuple[str, dict[str, Any]]:
    async def broken(session, principal, query):
        raise RuntimeError("boom")

    args = {"query": "AC filter", "context_id": "ctx"}
    with pytest.raises(ToolFailure):
        await h.tools(knowledge_search=broken).search_knowledge(**args)
    return SEARCH_KNOWLEDGE, args


async def _home_unavailable(h: Harness) -> tuple[str, dict[str, Any]]:
    h.principal = replace(h.principal, household_id="home_doesnotexist")
    with pytest.raises(ToolFailure):
        await h.tools().read(ToolName.HOUSEHOLD_PROFILE)
    return PROFILE, {}


@pytest.mark.parametrize(
    ("scenario", "outcome", "error_code"),
    [
        (_ok, ToolOutcome.OK, None),
        (_warned, ToolOutcome.WARNED, None),
        (_blocked, ToolOutcome.BLOCKED, None),
        (_denied, ToolOutcome.DENIED, ToolErrorCode.MISSING_SCOPE),
        (_home_unavailable, ToolOutcome.DENIED, ToolErrorCode.HOME_UNAVAILABLE),
        (_rate_limited, ToolOutcome.RATE_LIMITED, ToolErrorCode.RATE_LIMITED),
        (_tool_error, ToolOutcome.TOOL_ERROR, ToolErrorCode.INVALID_ARGUMENT),
        (_error, ToolOutcome.ERROR, ToolErrorCode.INTERNAL),
    ],
    ids=lambda value: getattr(value, "__name__", str(value)),
)
async def test_every_outcome_writes_exactly_one_row_with_the_callers_fields(harness, db_session, scenario, outcome, error_code):
    tool, arguments = await scenario(harness)

    [row] = await audit_rows(db_session, tool)
    principal = harness.principal
    assert row.outcome == outcome.value
    assert row.error_code == (error_code.value if error_code else None)
    assert (row.user_id, row.household_id) == (principal.user_id, principal.household_id)
    assert (row.client_id, row.client_name, row.token_id) == ("claude-desktop", "claude-desktop", principal.token_id)
    assert row.duration_ms >= 0
    assert json.loads(row.arg_keys_json) == sorted(arguments)
    assert row.args_digest == digest_arguments(arguments)


async def test_an_unauthenticated_call_is_counted_and_logged_but_has_no_row(db_session, home, caplog):
    h = Harness(db_session, None)
    before = calls(PROFILE, "denied")

    with caplog.at_level(logging.INFO, logger="volta.mcp.audit"), pytest.raises(ToolFailure, match="unauthenticated"):
        await h.tools().read(ToolName.HOUSEHOLD_PROFILE)

    assert await audit_rows(db_session) == []
    assert calls(PROFILE, "denied") == before + 1
    [line] = [r.getMessage() for r in caplog.records if r.name == "volta.mcp.audit"]
    assert "outcome=denied" in line and "error_code=unauthenticated" in line


async def test_the_duration_comes_from_the_injected_clock(harness, db_session):
    tools = harness.tools(monotonic=stepping_clock(10.0, 10.25), utcnow=lambda: NOW)
    await tools.read(ToolName.HOUSEHOLD_PROFILE)

    [row] = await audit_rows(db_session)
    assert row.duration_ms == 250
    assert row.created_at.replace(tzinfo=timezone.utc) == NOW


@dataclass(frozen=True, slots=True)
class NamedPrincipal(Principal):
    """A principal of an OAuth-registered client, which carries a display name besides its client id."""

    client_name: str | None = None


async def test_the_clients_display_name_is_recorded_when_it_has_one(db_session, home):
    writer = RecordingWriter()
    base = _principal(home)
    named = NamedPrincipal(**{f: getattr(base, f) for f in ("user_id", "household_id", "client_id", "token_id", "scopes")},
                           client_name="Claude Desktop")
    await Harness(db_session, named).tools(audit_writer=writer).read(ToolName.HOUSEHOLD_PROFILE)

    [record] = writer.records
    assert (record.client_id, record.client_name) == ("claude-desktop", "Claude Desktop")


# --- privacy -----------------------------------------------------------------------------------------------------------


async def test_arguments_are_never_stored_raw(harness, db_session):
    await harness.tools().search_knowledge(PRIVATE_QUERY, "private-ctx")

    [row] = await audit_rows(db_session, SEARCH_KNOWLEDGE)
    stored = " ".join(str(getattr(row, column.key)) for column in McpToolCall.__table__.columns)
    assert "99887766" not in stored and "Rose Villa" not in stored and "private-ctx" not in stored
    assert json.loads(row.arg_keys_json) == ["context_id", "query"]
    assert row.args_digest == digest_arguments({"query": PRIVATE_QUERY, "context_id": "private-ctx"})


def test_the_digest_ignores_key_order_and_changes_with_any_value():
    assert digest_arguments({"a": 1, "b": "x"}) == digest_arguments({"b": "x", "a": 1})
    assert digest_arguments({"a": 1, "b": "x"}) != digest_arguments({"a": 1, "b": "y"})
    assert len(digest_arguments({})) == 64


async def test_the_log_line_has_the_call_fields_but_no_arguments(harness):
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.addFilter(CorrelationFilter())
    handler.setFormatter(JsonFormatter())
    audit_logger = logging.getLogger("volta.mcp.audit")
    audit_logger.addHandler(handler)
    previous = audit_logger.level
    audit_logger.setLevel(logging.INFO)
    try:
        await harness.tools().search_knowledge(PRIVATE_QUERY, "ctx-log")
    finally:
        audit_logger.removeHandler(handler)
        audit_logger.setLevel(previous)

    [line] = stream.getvalue().splitlines()
    payload = json.loads(line)
    assert payload["logger"] == "volta.mcp.audit" and payload["level"] == "INFO"
    message = payload["message"]
    for field in ("tool=search_knowledge", "outcome=ok", "client=claude-desktop", f"household={harness.principal.household_id}"):
        assert field in message
    assert "duration_ms=" in message and "99887766" not in line and "ctx-log" not in line


# --- fail open and own transaction --------------------------------------------------------------------------------------


async def test_a_failing_audit_write_still_returns_the_result_and_is_counted(harness, caplog):
    before = failures()

    with caplog.at_level(logging.ERROR, logger="volta.mcp.audit"):
        out = await harness.tools(audit_writer=FailingWriter()).read(ToolName.HOUSEHOLD_PROFILE)

    assert out["trust"] == "trusted"
    assert failures() == before + 1
    assert any("mcp audit write failed" in r.getMessage() for r in caplog.records)


async def test_a_failing_audit_write_keeps_the_tools_own_error(harness):
    before = failures()
    with pytest.raises(ToolFailure, match="YYYY-MM-DD"):
        await harness.tools(audit_writer=FailingWriter()).read(ToolName.DAILY_ENERGY_SUMMARY, date="bad")
    assert failures() == before + 1


async def test_the_audit_row_survives_a_rolled_back_tool_transaction(db_session, home):
    async def writes_then_fails(session, principal, query):
        session.add(ActionAuditEvent(proposal_id="p-1", user_id=principal.user_id, household_id=principal.household_id, event="probe"))
        await session.flush()
        raise RuntimeError("fails after writing")

    h = Harness(db_session, _principal(home))
    scope = savepoint_scope(db_session)
    tools = h.tools(session_scope=scope, audit_writer=SqlToolCallAuditWriter(scope), knowledge_search=writes_then_fails)

    with pytest.raises(ToolFailure):
        await tools.search_knowledge("AC filter", "ctx-rb")

    probes = (await db_session.execute(select(func.count()).select_from(ActionAuditEvent))).scalar_one()
    assert probes == 0, "the tool's transaction was rolled back"
    [row] = await audit_rows(db_session)
    assert row.outcome == "error" and row.tool == SEARCH_KNOWLEDGE


# --- tracing -----------------------------------------------------------------------------------------------------------


async def test_each_call_emits_one_span_with_its_attributes(harness, tracer, spans):
    await harness.tools(tracer=tracer).read(ToolName.HOUSEHOLD_PROFILE)

    [span] = spans.get_finished_spans()
    assert span.name == f"mcp.tool {PROFILE}"
    attributes = dict(span.attributes or {})
    assert attributes["mcp.tool.name"] == PROFILE
    assert attributes["mcp.client.id"] == "claude-desktop"
    assert attributes["mcp.outcome"] == "ok"
    assert attributes["volta.household_id"] == harness.principal.household_id
    assert isinstance(attributes["mcp.duration_ms"], int)
    assert span.status.status_code is StatusCode.UNSET


async def test_a_failed_call_marks_its_span_as_an_error(harness, tracer, spans):
    with pytest.raises(ToolFailure):
        await harness.tools(tracer=tracer, rate_limiter=DenyAll()).read(ToolName.HOUSEHOLD_PROFILE)

    [span] = spans.get_finished_spans()
    assert span.attributes["mcp.outcome"] == "rate_limited"
    assert span.status.status_code is StatusCode.ERROR


async def test_a_blocked_proposal_is_a_result_not_a_span_error(harness, tracer, spans):
    await _blocked(harness)  # untraced search first, then the traced proposal below
    spans.clear()
    harness.knowledge.passages = [_passage(POISON_DOC, POISON, "Inverter manual")]
    await harness.tools(tracer=tracer).propose_device_action("turn on the AC", "conv-b")

    [span] = spans.get_finished_spans()
    assert span.attributes["mcp.outcome"] == "blocked" and span.status.status_code is StatusCode.UNSET


async def test_span_attributes_never_include_arguments(harness, tracer, spans):
    await harness.tools(tracer=tracer).search_knowledge(PRIVATE_QUERY, "ctx-span")
    [span] = spans.get_finished_spans()
    assert "99887766" not in json.dumps(dict(span.attributes or {}))


# --- activity API ------------------------------------------------------------------------------------------------------


def _row(user: uuid.UUID, home: str, *, minutes_ago: int, tool: str = PROFILE, outcome: ToolOutcome = ToolOutcome.OK) -> McpToolCall:
    return ToolCallRecord.from_call(
        created_at=NOW - timedelta(minutes=minutes_ago),
        user_id=user,
        household_id=home,
        client_id="claude-desktop",
        client_name="Claude Desktop",
        token_id=uuid.uuid4().hex,
        tool=tool,
        outcome=outcome,
        error_code=None,
        duration_ms=minutes_ago,
        arguments={},
    ).to_row()


async def _second_home(db_session, owner: SolarSystem) -> SolarSystem:
    system = SolarSystem(
        user_id=owner.user_id, panel_type="Mono", panel_qty=4, system_type="On-grid", location="Mumbai, India",
        inverter_brand="Growatt", inverter_capacity_kw=Decimal("3"), is_complete=True,
    )
    db_session.add(system)
    await db_session.flush()
    return system


@pytest.fixture
async def api(db_session) -> AsyncIterator[AsyncClient]:
    app = FastAPI()
    register_exception_handlers(app)
    app.include_router(mcp_router)

    async def test_db():
        yield db_session

    app.dependency_overrides[get_db] = test_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
        yield http


def _auth(user_id: uuid.UUID) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user_id)}"}


async def test_activity_lists_only_the_callers_rows_newest_first(api, db_session, home):
    other = await _home(db_session, email="audit-other@example.com")
    db_session.add_all(
        [
            _row(home.user_id, home.household_id, minutes_ago=30),
            _row(home.user_id, home.household_id, minutes_ago=5, tool=SEARCH_KNOWLEDGE),
            _row(home.user_id, home.household_id, minutes_ago=60, outcome=ToolOutcome.DENIED),
            _row(other.user_id, other.household_id, minutes_ago=1),
        ]
    )
    await db_session.flush()

    response = await api.get("/integrations/mcp/activity", headers=_auth(home.user_id))

    assert response.status_code == 200, response.text
    body = response.json()
    assert [item["duration_ms"] for item in body] == [5, 30, 60]
    assert {item["household_id"] for item in body} == {home.household_id}
    assert set(body[0]) == {
        "id", "created_at", "client_id", "client_name", "tool", "outcome", "error_code", "duration_ms", "household_id"
    }
    assert body[0]["tool"] == SEARCH_KNOWLEDGE and body[0]["client_name"] == "Claude Desktop"


async def test_activity_covers_all_homes_or_one_when_asked(api, db_session, home):
    second = await _second_home(db_session, home)
    db_session.add_all(
        [_row(home.user_id, home.household_id, minutes_ago=10), _row(home.user_id, second.household_id, minutes_ago=20)]
    )
    await db_session.flush()
    headers = _auth(home.user_id)

    everything = (await api.get("/integrations/mcp/activity", headers=headers)).json()
    one = (await api.get(f"/integrations/mcp/activity?household_id={second.household_id}", headers=headers)).json()

    assert [item["household_id"] for item in everything] == [home.household_id, second.household_id]
    assert [item["household_id"] for item in one] == [second.household_id]


async def test_activity_for_someone_elses_home_is_not_found(api, db_session, home):
    other = await _home(db_session, email="audit-stranger@example.com")
    db_session.add(_row(other.user_id, other.household_id, minutes_ago=1))
    await db_session.flush()

    response = await api.get(f"/integrations/mcp/activity?household_id={other.household_id}", headers=_auth(home.user_id))

    assert response.status_code == 404


async def test_activity_limit_is_applied_and_bounded(api, db_session, home):
    db_session.add_all([_row(home.user_id, home.household_id, minutes_ago=m) for m in range(5)])
    await db_session.flush()
    headers = _auth(home.user_id)

    limited = await api.get("/integrations/mcp/activity?limit=2", headers=headers)
    assert [item["duration_ms"] for item in limited.json()] == [0, 1]
    assert (await api.get(f"/integrations/mcp/activity?limit={ACTIVITY_LIMIT_MAX}", headers=headers)).status_code == 200
    for bad in (0, ACTIVITY_LIMIT_MAX + 1):
        assert (await api.get(f"/integrations/mcp/activity?limit={bad}", headers=headers)).status_code == 400


async def test_activity_needs_a_signed_in_user(api):
    assert (await api.get("/integrations/mcp/activity")).status_code == 401


# --- retention, export and erasure -------------------------------------------------------------------------------------


async def test_the_retention_sweep_deletes_only_rows_past_the_window_in_batches(db_session, home):
    old = [_row(home.user_id, home.household_id, minutes_ago=(91 * 24 * 60) + m) for m in range(5)]
    recent = [_row(home.user_id, home.household_id, minutes_ago=(89 * 24 * 60))]
    db_session.add_all(old + recent)
    await db_session.flush()

    removed = await purge_expired_tool_calls(db_session, retention_days=90, now=NOW, batch_size=2)

    assert removed == 5
    assert [row.id for row in await audit_rows(db_session)] == [recent[0].id]


async def test_the_platform_maintenance_sweep_applies_the_audit_retention(db_session, home):
    db_session.add(_row(home.user_id, home.household_id, minutes_ago=2 * 24 * 60))
    await db_session.flush()

    assert await purge_mcp_audit(db_session, retention_days=1, now=NOW) == 1
    assert await audit_rows(db_session) == []


async def test_the_retention_sweep_refuses_a_window_below_one_day(db_session):
    with pytest.raises(ValueError):
        await purge_expired_tool_calls(db_session, retention_days=0, now=NOW)


async def test_erasure_deletes_the_users_rows_and_keeps_everyone_elses(db_session, home):
    other = await _home(db_session, email="audit-keeps@example.com")
    db_session.add_all([_row(home.user_id, home.household_id, minutes_ago=1), _row(other.user_id, other.household_id, minutes_ago=1)])
    await db_session.flush()

    report = await UserDataEraser(db_session).erase(home.user_id)

    assert report.rows["mcp_tool_calls"] == 1
    assert [row.user_id for row in await audit_rows(db_session)] == [other.user_id]


async def test_export_includes_the_users_rows_only(db_session, home):
    other = await _home(db_session, email="audit-export-other@example.com")
    db_session.add_all([_row(home.user_id, home.household_id, minutes_ago=1), _row(other.user_id, other.household_id, minutes_ago=1)])
    await db_session.flush()
    user = await db_session.get(User, home.user_id)

    data = await UserDataExporter(db_session).export(user)

    [activity] = data["ai_client_activity"]
    assert activity["household_id"] == home.household_id and activity["tool"] == PROFILE
    assert activity["arg_keys"] == [] and "user_id" not in activity


# --- migration ---------------------------------------------------------------------------------------------------------


def _load_migration():
    spec = importlib.util.spec_from_file_location("mcp_tool_call_audit_migration", MIGRATION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _apply_migration(*, downgrade: bool) -> sa.Inspector:
    engine = sa.create_engine("sqlite://")
    with engine.begin() as connection, Operations.context(MigrationContext.configure(connection)):
        module = _load_migration()
        module.upgrade()
        if downgrade:
            module.downgrade()
    return sa.inspect(engine)


def test_the_migration_creates_the_orm_table_and_its_indexes():
    inspector = _apply_migration(downgrade=False)
    columns = {c["name"]: c for c in inspector.get_columns("mcp_tool_calls")}
    orm = McpToolCall.__table__.columns
    assert set(columns) == {c.name for c in orm}
    for name, column in columns.items():
        assert bool(column["nullable"]) == bool(orm[name].nullable), name
        if hasattr(orm[name].type, "length") and orm[name].type.length:
            assert column["type"].length == orm[name].type.length, name
    leading = {i["name"]: i["column_names"][0] for i in inspector.get_indexes("mcp_tool_calls")}
    assert leading == {
        "ix_mcp_tool_calls_user_created": "user_id",
        "ix_mcp_tool_calls_household_created": "household_id",
        "ix_mcp_tool_calls_created_at": "created_at",
    }
    assert set(leading) == {index.name for index in McpToolCall.__table__.indexes}


def test_the_migration_downgrade_drops_the_table():
    assert "mcp_tool_calls" not in _apply_migration(downgrade=True).get_table_names()


def test_the_migration_follows_the_oauth_migration_on_a_single_head():
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "alembic"))
    scripts = ScriptDirectory.from_config(config)
    assert scripts.get_revision("2026121903").down_revision == "2026121902"
    assert len(scripts.get_heads()) == 1


# --- connection info for the app's "How to connect" instructions -------------------------------------------------------


async def test_connection_info_gives_the_public_mcp_address_and_sign_in_method(api, home, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "MCP_PUBLIC_URL", "https://mcp.volta.example/mcp")
    monkeypatch.setattr(settings, "MCP_OAUTH_ENABLED", False)

    response = await api.get("/integrations/mcp/info", headers=_auth(home.user_id))

    assert response.status_code == 200, response.text
    assert response.json() == {
        "mcp_url": "https://mcp.volta.example/mcp",
        "oauth_enabled": False,
        "scopes": ["actions:propose", "energy:read", "knowledge:read"],
    }


async def test_connection_info_requires_login(api):
    assert (await api.get("/integrations/mcp/info")).status_code == 401
