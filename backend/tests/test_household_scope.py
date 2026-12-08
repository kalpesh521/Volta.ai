"""
The selected home reaches every per-home endpoint: `?household_id=` picks one of the caller's homes, another user's home is
a 404 (never their data), and an omitted home means the primary one. Also: a device proposal made for a second home can
be confirmed from a screen that sent no home, but never by another user.
"""
import uuid
from datetime import datetime

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.agents_platform.history.service import HistoryStore
from app.models.user import User
from app.modules.assistant.notifications.deliver import save_notification
from tests.assistant_helpers import TZ, auth_headers, ingest, make_tick
from tests.onboarding_helpers import complete_hybrid_onboarding
from tests.test_action_confirmation import PROPOSE, _confirm, publisher  # noqa: F401  (fixture)
from tests.test_conversation_history import _conversation, _message, history_settings
from tests.test_safe_actions import HEATER

PER_HOME_ENDPOINTS = [
    ("GET", "/v2/assistant/recommendations"),
    ("POST", f"/v2/assistant/recommendations/{uuid.uuid4().hex}/seen"),
    ("POST", f"/v2/assistant/recommendations/{uuid.uuid4().hex}/dismiss"),
    ("POST", f"/v2/assistant/recommendations/{uuid.uuid4().hex}/acted"),
    ("GET", "/assistant/notifications"),
    ("POST", "/assistant/notifications/scan"),
    ("POST", f"/assistant/notifications/{uuid.uuid4()}/read"),
    ("GET", "/v2/assistant/automations"),
    ("POST", f"/v2/assistant/automations/{uuid.uuid4().hex}/pause"),
    ("POST", f"/v2/assistant/automations/{uuid.uuid4().hex}/resume"),
    ("DELETE", f"/v2/assistant/automations/{uuid.uuid4().hex}"),
    ("GET", "/v2/assistant/memory"),
    ("POST", "/assistant/actions/abc123/reject"),
    ("GET", "/knowledge/documents"),
]


async def _user_with_home(client: AsyncClient, email: str) -> tuple[dict[str, str], str]:
    headers = await auth_headers(client, email)
    return headers, await complete_hybrid_onboarding(client, headers)


async def _user_id(db_session, email: str) -> uuid.UUID:
    return (await db_session.execute(select(User.id).where(User.email == email))).scalar_one()


@pytest.mark.parametrize(("method", "path"), PER_HOME_ENDPOINTS)
async def test_another_users_home_is_a_404_on_every_per_home_endpoint(client: AsyncClient, method: str, path: str):
    _, victim_home = await _user_with_home(client, f"scope-victim-{method}{len(path)}@example.com")
    attacker, _ = await _user_with_home(client, f"scope-attacker-{method}{len(path)}@example.com")

    response = await client.request(method, path, headers=attacker, params={"household_id": victim_home})

    assert response.status_code == 404, (path, response.text)


async def test_the_old_demo_id_home_001_is_no_longer_a_silent_alias_for_the_primary_home(client: AsyncClient):
    headers, _ = await _user_with_home(client, "scope-demo-id@example.com")

    explicit = await client.get("/assistant/notifications", headers=headers, params={"household_id": "home_001"})
    omitted = await client.get("/assistant/notifications", headers=headers)

    assert explicit.status_code == 404  # an id that is not the caller's home, like any other
    assert omitted.status_code == 200  # no home given: still the primary home


async def test_notifications_are_listed_and_read_per_home(client: AsyncClient, db_session):
    email = "scope-two-homes@example.com"
    headers, home_a = await _user_with_home(client, email)
    home_b = await complete_hybrid_onboarding(client, headers, create_new=True)
    row = await save_notification(
        db_session, user_id=await _user_id(db_session, email), household_id=home_b,
        kind="low_battery", title="Battery is low", body="At 12%.", dedupe="none",
    )
    await db_session.commit()

    def listed(home: str | None):
        return client.get("/assistant/notifications", headers=headers, params={"household_id": home} if home else None)

    assert [n["id"] for n in (await listed(home_b)).json()] == [str(row.id)]
    assert (await listed(home_a)).json() == []
    assert (await listed(None)).json() == []  # primary home is A

    wrong_home = await client.post(
        f"/assistant/notifications/{row.id}/read", headers=headers, params={"household_id": home_a}
    )
    assert wrong_home.status_code == 404
    right_home = await client.post(
        f"/assistant/notifications/{row.id}/read", headers=headers, params={"household_id": home_b}
    )
    assert right_home.status_code == 200 and right_home.json()["read"] is True


async def _second_home_proposal(client: AsyncClient, email: str) -> tuple[dict[str, str], str, dict]:
    headers, _ = await _user_with_home(client, email)
    home_b = await complete_hybrid_onboarding(client, headers, create_new=True)
    now = datetime.now(TZ).replace(microsecond=0)
    await ingest(client, make_tick(now, household_id=home_b, soc=70, solar_kw=3.2, load_kw=0.8, devices=[HEATER]))
    response = await client.post(
        PROPOSE, json={"question": "Run the water heater now."}, headers=headers, params={"household_id": home_b}
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "awaiting_confirmation"
    return headers, home_b, response.json()


async def test_a_second_home_proposal_can_be_confirmed_without_naming_the_home(client, publisher):  # noqa: F811
    headers, home_b, proposal = await _second_home_proposal(client, "scope-confirm@example.com")

    response = await client.post(_confirm(proposal["proposal_id"]), json={"confirmed": True}, headers=headers)

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "queued"
    assert [command.household_id for command in publisher.commands] == [home_b]  # the proposal's own home


async def test_a_second_home_proposal_can_be_confirmed_naming_its_home(client, publisher):  # noqa: F811
    headers, home_b, proposal = await _second_home_proposal(client, "scope-confirm-named@example.com")

    response = await client.post(
        _confirm(proposal["proposal_id"]), json={"confirmed": True}, headers=headers, params={"household_id": home_b}
    )

    assert response.status_code == 200 and response.json()["status"] == "queued"


async def test_another_user_cannot_confirm_or_read_a_proposal(client, publisher):  # noqa: F811
    _, home_b, proposal = await _second_home_proposal(client, "scope-owner@example.com")
    stranger, _ = await _user_with_home(client, "scope-stranger@example.com")

    own_home = await client.post(_confirm(proposal["proposal_id"]), json={"confirmed": True}, headers=stranger)
    victim_home = await client.post(
        _confirm(proposal["proposal_id"]), json={"confirmed": True}, headers=stranger, params={"household_id": home_b}
    )

    assert own_home.status_code == 409 and own_home.json()["error"]["message"] == "Action not found."
    assert victim_home.status_code == 404
    assert publisher.commands == []


async def test_conversation_history_can_be_narrowed_to_one_home(db_session):
    store = HistoryStore(db_session, history_settings())
    now = datetime.now(TZ)
    me, someone = uuid.uuid4(), uuid.uuid4()
    home_a = await _conversation(db_session, me, household="home_a")
    home_b = await _conversation(db_session, me, household="home_b")
    theirs = await _conversation(db_session, someone, household="home_a")
    for ref in (home_a, home_b, theirs):
        await _message(db_session, ref, age_days=0.1, now=now)

    assert {c.id for c in await store.list_conversations(me)} == {home_a.id, home_b.id}
    assert [c.id for c in await store.list_conversations(me, household_id="home_b")] == [home_b.id]
    assert [c.id for c in await store.list_conversations(me, household_id="home_a")] == [home_a.id]
    assert await store.list_conversations(me, household_id="home_zzz") == []
