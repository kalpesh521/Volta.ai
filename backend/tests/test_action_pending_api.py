"""
Pending device actions and where they came from.

`GET /assistant/actions?status=awaiting_confirmation` lists only proposals the user can still confirm (a past-deadline
row is "expired", a CONFIRMING claim still reads as waiting), each with its audit trail, its origin ("app" or "mcp"), the
MCP client's name, the request as written and, for MCP proposals, the provenance gate's decision. Also: the migration
that adds those columns, and the ActionOrigin rules.
"""
from __future__ import annotations

import importlib.util
import json
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.config import Config
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from pydantic import ValidationError
from sqlalchemy import event, select

from app.agents_platform.agents.device_action.deps import get_action_graph, get_command_publisher
from app.agents_platform.agents.device_action.models import ActionAuditEvent, ActionProposal
from app.agents_platform.agents.device_action.publisher import RecordingPublisher
from app.agents_platform.agents.device_action.schemas import ActionOrigin, ActionProvenanceOut
from app.agents_platform.agents.device_action.service import AWAITING, CONFIRMING, ActionService
from app.core.config import settings
from app.modules.energy.service import EnergyService
from app.modules.energy.store import energy_store
from app.modules.onboarding.repository import OnboardingRepository
from main import app
from tests.assistant_helpers import TZ, auth_headers, ingest, make_tick
from tests.onboarding_helpers import complete_hybrid_onboarding
from tests.test_action_confirmation import PROPOSE
from tests.test_safe_actions import HEATER

LIST = "/assistant/actions"
BACKEND = Path(__file__).resolve().parent.parent
MIGRATION = BACKEND / "alembic" / "versions" / "2026121901_action_proposal_origin.py"
NOW = datetime.now(timezone.utc)
WARN_PROVENANCE = ActionProvenanceOut.model_validate(
    {
        "verdict": "warn",
        "reasons": ["document_mentions_device"],
        "sources": [{"kind": "knowledge", "ref": "doc-1", "title": "Heater manual", "page": 4, "trust": "untrusted"}],
    }
)


@pytest.fixture
def publisher(monkeypatch) -> RecordingPublisher:
    """Device control on, kill switch off, commands recorded instead of sent."""
    recorder = RecordingPublisher()
    app.dependency_overrides[get_command_publisher] = lambda: recorder
    monkeypatch.setattr(settings, "DEVICE_CONTROL_ENABLED", True)
    monkeypatch.setattr(settings, "DEVICE_KILL_SWITCH", False)
    yield recorder
    app.dependency_overrides.pop(get_command_publisher, None)


async def _home(client, email: str) -> tuple[dict[str, str], str, uuid.UUID]:
    headers = await auth_headers(client, email)
    household_id = await complete_hybrid_onboarding(client, headers)
    me = await client.get("/auth/me", headers=headers)
    return headers, household_id, uuid.UUID(me.json()["id"])


def _row(
    user_id: uuid.UUID,
    household_id: str,
    status: str,
    *,
    age_minutes: int,
    expires_in: timedelta | None = None,
    origin: str = "app",
    client: str | None = None,
) -> ActionProposal:
    created = NOW - timedelta(minutes=age_minutes)
    return ActionProposal(
        id=uuid.uuid4().hex,
        user_id=user_id,
        household_id=household_id,
        question=f"turn on the water heater ({status}, {age_minutes})",
        device="water_heater",
        command="on",
        status=status,
        expires_at=NOW + expires_in if expires_in is not None else None,
        origin=origin,
        origin_client=client,
        created_at=created,
        updated_at=created,
    )


def _ids(response) -> list[str]:
    assert response.status_code == 200, response.text
    return [item["proposal_id"] for item in response.json()]


# --- the status filter ------------------------------------------------------------------------------------------------


async def test_pending_lists_only_confirmable_rows_newest_first(client, db_session):
    headers, home, user_id = await _home(client, "pending-filter@example.com")
    waiting_old = _row(user_id, home, AWAITING, age_minutes=3, expires_in=timedelta(minutes=2))
    claiming = _row(user_id, home, CONFIRMING, age_minutes=2, expires_in=timedelta(minutes=2))
    waiting_new = _row(user_id, home, AWAITING, age_minutes=1, expires_in=timedelta(minutes=2))
    past_deadline = _row(user_id, home, AWAITING, age_minutes=0, expires_in=-timedelta(seconds=5))
    rejected = _row(user_id, home, "rejected", age_minutes=0)
    queued = _row(user_id, home, "queued", age_minutes=0)
    db_session.add_all([waiting_old, claiming, waiting_new, past_deadline, rejected, queued])
    await db_session.flush()

    pending = await client.get(LIST, headers=headers, params={"status": "awaiting_confirmation"})

    assert _ids(pending) == [waiting_new.id, claiming.id, waiting_old.id]
    assert {item["status"] for item in pending.json()} == {"awaiting_confirmation"}
    assert all(item["expires_at"] is not None for item in pending.json())

    limited = await client.get(LIST, headers=headers, params={"status": "awaiting_confirmation", "limit": 2})
    assert _ids(limited) == [waiting_new.id, claiming.id]

    everything = await client.get(LIST, headers=headers)
    assert len(_ids(everything)) == 6  # no status: every row, as before


async def test_expired_includes_swept_and_past_deadline_rows(client, db_session):
    headers, home, user_id = await _home(client, "pending-expired@example.com")
    swept = _row(user_id, home, "expired", age_minutes=5)
    past_deadline = _row(user_id, home, AWAITING, age_minutes=4, expires_in=-timedelta(minutes=1))
    claim_past_deadline = _row(user_id, home, CONFIRMING, age_minutes=3, expires_in=-timedelta(minutes=1))
    still_waiting = _row(user_id, home, AWAITING, age_minutes=2, expires_in=timedelta(minutes=1))
    db_session.add_all([swept, past_deadline, claim_past_deadline, still_waiting])
    await db_session.flush()

    expired = await client.get(LIST, headers=headers, params={"status": "expired"})

    assert _ids(expired) == [claim_past_deadline.id, past_deadline.id, swept.id]
    assert {item["status"] for item in expired.json()} == {"expired"}


async def test_other_statuses_filter_on_the_stored_status(client, db_session):
    headers, home, user_id = await _home(client, "pending-other@example.com")
    rows = {status: _row(user_id, home, status, age_minutes=i) for i, status in enumerate(["rejected", "queued", "applied"])}
    db_session.add_all(rows.values())
    await db_session.flush()

    for status, row in rows.items():
        assert _ids(await client.get(LIST, headers=headers, params={"status": status})) == [row.id]
    assert _ids(await client.get(LIST, headers=headers, params={"status": "failed"})) == []


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 51}, {"status": "confirming"}, {"status": "pending"}])
async def test_bad_list_parameters_are_a_400(client, params):
    headers, _, _ = await _home(client, f"pending-bad-{len(str(params))}-{list(params.values())[0]}@example.com")

    response = await client.get(LIST, headers=headers, params=params)

    assert response.status_code == 400, response.text


async def test_the_list_never_shows_another_users_or_another_homes_proposals(client, db_session):
    headers, home_a, me = await _home(client, "pending-owner@example.com")
    home_b = await complete_hybrid_onboarding(client, headers, create_new=True)
    _, other_home, other_user = await _home(client, "pending-stranger@example.com")
    mine_a = _row(me, home_a, AWAITING, age_minutes=1, expires_in=timedelta(minutes=2))
    mine_b = _row(me, home_b, AWAITING, age_minutes=1, expires_in=timedelta(minutes=2))
    theirs = _row(other_user, other_home, AWAITING, age_minutes=1, expires_in=timedelta(minutes=2))
    # The same home id with another user's id: ownership is checked on the user, not only the home.
    planted = _row(other_user, home_a, AWAITING, age_minutes=1, expires_in=timedelta(minutes=2))
    db_session.add_all([mine_a, mine_b, theirs, planted])
    await db_session.flush()

    pending = {"status": "awaiting_confirmation"}
    assert _ids(await client.get(LIST, headers=headers, params=pending)) == [mine_a.id]
    assert _ids(await client.get(LIST, headers=headers, params={**pending, "household_id": home_b})) == [mine_b.id]
    stranger_home = await client.get(LIST, headers=headers, params={**pending, "household_id": other_home})
    assert stranger_home.status_code == 404


# --- audit trail in the list ------------------------------------------------------------------------------------------


async def test_list_items_carry_their_audit_events_loaded_in_one_query(client, db_session):
    headers, home, user_id = await _home(client, "pending-audit@example.com")
    rows = [_row(user_id, home, AWAITING, age_minutes=i, expires_in=timedelta(minutes=2)) for i in range(3)]
    db_session.add_all(rows)
    for index, row in enumerate(rows):
        for step, name in enumerate(["proposed", "mcp_proposed"][: index + 1]):
            db_session.add(
                ActionAuditEvent(
                    proposal_id=row.id,
                    user_id=user_id,
                    household_id=home,
                    event=name,
                    created_at=NOW - timedelta(minutes=10) + timedelta(seconds=step),
                )
            )
    await db_session.flush()

    statements: list[str] = []

    def count(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    engine = db_session.bind.sync_engine  # the engine the request's session runs on (conftest overrides get_db)
    event.listen(engine, "before_cursor_execute", count)
    try:
        listed = await client.get(LIST, headers=headers, params={"status": "awaiting_confirmation"})
    finally:
        event.remove(engine, "before_cursor_execute", count)

    assert listed.status_code == 200, listed.text
    by_id = {item["proposal_id"]: [e["event"] for e in item["audit"]] for item in listed.json()}
    assert by_id == {rows[0].id: ["proposed"], rows[1].id: ["proposed", "mcp_proposed"], rows[2].id: ["proposed", "mcp_proposed"]}
    audit_selects = [s for s in statements if s.lstrip().upper().startswith("SELECT") and "FROM action_audit_events" in s]
    assert len(audit_selects) == 1, audit_selects


# --- origin round trip ------------------------------------------------------------------------------------------------


async def _service_and_home(db_session, household_id: str):
    system = await OnboardingRepository(db_session).get_system_by_household(household_id)
    service = ActionService(
        db=db_session, energy=EnergyService(energy_store), graph=get_action_graph(), publisher=RecordingPublisher()
    )
    return service, system


async def _with_heater(client, household_id: str) -> None:
    now = datetime.now(TZ).replace(microsecond=0)
    await ingest(client, make_tick(now, household_id=household_id, soc=70, solar_kw=3.2, load_kw=0.8, devices=[HEATER]))


async def test_an_app_proposal_reads_back_as_app_everywhere(client, db_session, publisher):
    headers, home, _ = await _home(client, "origin-app@example.com")
    await _with_heater(client, home)

    proposed = await client.post(PROPOSE, json={"question": "Run the water heater now."}, headers=headers)

    body = proposed.json()
    assert body["status"] == "awaiting_confirmation", body
    assert body["origin"] == "app" and body["origin_client"] is None and body["provenance"] is None
    assert body["request_text"] == "Run the water heater now." and body["created_at"] is not None
    shown = (await client.get(f"{LIST}/{body['proposal_id']}", headers=headers)).json()
    (listed,) = (await client.get(LIST, headers=headers, params={"status": "awaiting_confirmation"})).json()
    for item in (shown, listed):
        assert item["origin"] == "app" and item["origin_client"] is None and item["provenance"] is None
        assert item["request_text"] == "Run the water heater now." and item["created_at"] is not None
    row = await db_session.get(ActionProposal, body["proposal_id"])
    assert row.origin == "app" and row.origin_client is None and row.provenance_json is None


async def test_an_mcp_proposal_stores_and_returns_its_origin_and_names_the_client(client, db_session, publisher):
    headers, home, user_id = await _home(client, "origin-mcp@example.com")
    await _with_heater(client, home)
    service, system = await _service_and_home(db_session, home)
    origin = ActionOrigin(kind="mcp", client="claude-desktop", provenance=WARN_PROVENANCE)

    returned = await service.propose(system, user_id, "Run the water heater now.", origin=origin)

    assert returned.status == "awaiting_confirmation", returned
    assert returned.origin == "mcp" and returned.origin_client == "claude-desktop"
    assert returned.provenance == WARN_PROVENANCE and returned.request_text == "Run the water heater now."
    assert returned.created_at is not None
    row = await db_session.get(ActionProposal, returned.proposal_id)
    assert row.origin == "mcp" and row.origin_client == "claude-desktop"
    assert json.loads(row.provenance_json) == WARN_PROVENANCE.model_dump()

    shown = (await client.get(f"{LIST}/{returned.proposal_id}", headers=headers)).json()
    (listed,) = (await client.get(LIST, headers=headers, params={"status": "awaiting_confirmation"})).json()
    for item in (shown, listed):
        assert item["origin"] == "mcp" and item["origin_client"] == "claude-desktop"
        assert item["provenance"] == WARN_PROVENANCE.model_dump()
        assert item["request_text"] == "Run the water heater now."

    notes = (await client.get("/assistant/notifications", headers=headers)).json()
    waiting = next(n for n in notes if n["kind"] == "action_waiting_confirmation")
    assert waiting["body"] == "Confirm turning on the water heater (requested by claude-desktop via MCP)."
    assert waiting["ref_id"] == returned.proposal_id

    confirmed = await client.post(f"{LIST}/{returned.proposal_id}/confirm", json={"confirmed": True}, headers=headers)
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["status"] == "queued" and confirmed.json()["origin"] == "mcp"


async def test_an_app_proposal_notification_names_no_client(client, db_session, publisher):
    headers, home, _ = await _home(client, "origin-note-app@example.com")
    await _with_heater(client, home)
    await client.post(PROPOSE, json={"question": "Run the water heater now."}, headers=headers)

    notes = (await client.get("/assistant/notifications", headers=headers)).json()

    waiting = next(n for n in notes if n["kind"] == "action_waiting_confirmation")
    assert waiting["body"] == "Confirm turning on the water heater."


async def test_every_proposal_gets_its_own_notice_even_while_an_older_one_is_unread(client, db_session, publisher):
    """Found live: a stale unread "waiting" notice from an earlier proposal hid every later proposal's notice."""
    from app.modules.assistant.notifications.models import HomeNotification

    headers, home, user_id = await _home(client, "notice-each@example.com")
    await _with_heater(client, home)
    db_session.add(
        HomeNotification(
            user_id=user_id,
            household_id=home,
            kind="action_waiting_confirmation",
            priority="info",
            title="Action waiting for confirmation",
            body="Confirm turning on the water heater.",
            ref_id="an-older-proposal",
        )
    )
    await db_session.commit()

    proposed = (await client.post(PROPOSE, json={"question": "Run the water heater now."}, headers=headers)).json()

    notes = (await client.get("/assistant/notifications", headers=headers)).json()
    waiting = {n["ref_id"]: n for n in notes if n["kind"] == "action_waiting_confirmation"}
    assert set(waiting) == {"an-older-proposal", proposed["proposal_id"]}
    assert not waiting[proposed["proposal_id"]]["read"]


@pytest.mark.parametrize("answer", ["confirm", "reject"])
async def test_answering_a_proposal_marks_its_notice_read_and_only_its_own(client, db_session, publisher, answer):
    from app.modules.assistant.notifications.models import HomeNotification

    headers, home, user_id = await _home(client, f"notice-close-{answer}@example.com")
    await _with_heater(client, home)
    db_session.add(
        HomeNotification(
            user_id=user_id,
            household_id=home,
            kind="action_waiting_confirmation",
            priority="info",
            title="Action waiting for confirmation",
            body="Confirm turning on the water heater.",
            ref_id="another-proposal",
        )
    )
    await db_session.commit()
    proposed = (await client.post(PROPOSE, json={"question": "Run the water heater now."}, headers=headers)).json()
    pid = proposed["proposal_id"]

    body = {"confirmed": True} if answer == "confirm" else None
    answered = await client.post(f"{LIST}/{pid}/{answer}", json=body, headers=headers)
    assert answered.status_code == 200, answered.text

    notes = (await client.get("/assistant/notifications", headers=headers)).json()
    read = {n["ref_id"]: n["read"] for n in notes if n["kind"] == "action_waiting_confirmation"}
    assert read == {pid: True, "another-proposal": False}


async def test_a_refused_proposal_on_a_paused_home_keeps_its_origin(client, db_session, monkeypatch):
    from app.agents_platform.agents.device_action import service as service_module

    async def paused(db, household_id):
        return True

    monkeypatch.setattr(service_module, "is_home_paused", paused)
    headers, home, user_id = await _home(client, "origin-paused@example.com")
    service, system = await _service_and_home(db_session, home)

    out = await service.propose(
        system, user_id, "turn on the heater", origin=ActionOrigin(kind="mcp", client="cursor")
    )

    assert out.status == "rejected" and out.origin == "mcp" and out.origin_client == "cursor"
    row = await db_session.get(ActionProposal, out.proposal_id)
    assert row.origin == "mcp" and row.origin_client == "cursor"


async def test_an_unreadable_provenance_does_not_hide_the_proposal(client, db_session):
    headers, home, user_id = await _home(client, "origin-corrupt@example.com")
    row = _row(user_id, home, AWAITING, age_minutes=1, expires_in=timedelta(minutes=2), origin="mcp", client="x")
    row.provenance_json = "{not json"
    db_session.add(row)
    await db_session.flush()

    (item,) = (await client.get(LIST, headers=headers, params={"status": "awaiting_confirmation"})).json()

    assert item["origin"] == "mcp" and item["provenance"] is None


async def test_a_row_without_origin_columns_set_reads_as_app(db_session):
    row = ActionProposal(id=uuid.uuid4().hex, user_id=uuid.uuid4(), household_id="h", question="q", status="rejected")
    db_session.add(row)
    await db_session.flush()

    stored = (await db_session.execute(select(ActionProposal.origin).where(ActionProposal.id == row.id))).scalar_one()

    assert stored == "app"


# --- ActionOrigin rules -----------------------------------------------------------------------------------------------


def test_origin_defaults_to_app():
    assert ActionOrigin().model_dump() == {"kind": "app", "client": None, "provenance": None}


@pytest.mark.parametrize(
    "kwargs",
    [
        {"kind": "mcp"},
        {"kind": "mcp", "client": ""},
        {"kind": "mcp", "client": "x" * 65},
        {"kind": "app", "client": "claude-desktop"},
        {"kind": "app", "provenance": {"verdict": "allow"}},
        {"kind": "mcp", "client": "c", "provenance": {"verdict": "block"}},
        {"kind": "other", "client": "c"},
    ],
)
def test_inconsistent_origins_are_refused(kwargs):
    with pytest.raises(ValidationError):
        ActionOrigin(**kwargs)


def test_a_valid_mcp_origin():
    origin = ActionOrigin(kind="mcp", client="x" * 64, provenance=WARN_PROVENANCE)
    assert origin.client == "x" * 64 and origin.provenance.verdict == "warn"


# --- migration 2026121901 ---------------------------------------------------------------------------------------------


def _load_migration():
    spec = importlib.util.spec_from_file_location("action_origin_migration", MIGRATION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _migrated(*, downgrade: bool = False) -> sa.Inspector:
    engine = sa.create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(
            sa.text(
                "CREATE TABLE action_proposals (id VARCHAR(64) PRIMARY KEY, user_id CHAR(32) NOT NULL, "
                "household_id VARCHAR(64) NOT NULL, status VARCHAR(32) NOT NULL)"
            )
        )
        connection.execute(sa.text("INSERT INTO action_proposals VALUES ('old', 'u', 'h', 'queued')"))
        with Operations.context(MigrationContext.configure(connection)):
            module = _load_migration()
            module.upgrade()
            if downgrade:
                module.downgrade()
        if not downgrade:
            assert connection.execute(sa.text("SELECT origin FROM action_proposals")).scalar_one() == "app"
    return sa.inspect(engine)


def test_the_migration_follows_the_history_switch():
    # The single-head check lives with the newest migration (tests/test_mcp_audit.py).
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "alembic"))
    scripts = ScriptDirectory.from_config(config)
    assert scripts.get_revision("2026121901").down_revision == "2026121201"


def test_the_migration_adds_the_orm_columns_and_the_pending_index():
    inspector = _migrated()
    columns = {c["name"]: c for c in inspector.get_columns("action_proposals")}
    orm = ActionProposal.__table__.columns
    for name in ("origin", "origin_client", "provenance_json"):
        assert bool(columns[name]["nullable"]) == bool(orm[name].nullable), name
    assert columns["origin"]["type"].length == orm["origin"].type.length == 16
    assert columns["origin_client"]["type"].length == orm["origin_client"].type.length == 64
    (index,) = [i for i in inspector.get_indexes("action_proposals") if i["name"] == "ix_action_proposals_pending"]
    assert index["column_names"] == ["user_id", "household_id", "status"]
    assert any(i.name == "ix_action_proposals_pending" for i in ActionProposal.__table__.indexes)


def test_the_migration_downgrade_removes_them():
    inspector = _migrated(downgrade=True)
    names = {c["name"] for c in inspector.get_columns("action_proposals")}
    assert not names & {"origin", "origin_client", "provenance_json"}
    assert "ix_action_proposals_pending" not in {i["name"] for i in inspector.get_indexes("action_proposals")}
