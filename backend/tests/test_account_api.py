"""
Self-service account endpoints: edit the profile, change the password, export everything, delete the account.

Deletion and password change re-authenticate (the access token alone is never enough); the export covers every table the
erasure empties, except the ones `export.NOT_EXPORTED` leaves out with a reason.
"""
from __future__ import annotations

import json
from http.cookies import SimpleCookie

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select

from app.agents_platform.erasure import ERASED
from app.core.config import settings
from app.core.security import create_access_token
from app.models.refresh_token import RefreshToken
from app.models.user import User
from app.modules.auth.deps import get_mail_port
from app.modules.auth.export import EXPORTED, NOT_EXPORTED, row_to_dict
from app.modules.knowledge.storage import DocumentStorage
from main import app
from tests.assistant_helpers import auth_headers
from tests.test_auth_cookie import COOKIE_HEADERS
from tests.test_erasure import make_person, owned

PASSWORD = "StrongPass123"


class Outbox:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []

    def send(self, template, to, **_context):
        self.sent.append((template, to))
        return "queued"


@pytest.fixture
def outbox(client):
    box = Outbox()
    app.dependency_overrides[get_mail_port] = lambda: box
    return box


async def _user(db, email: str) -> User | None:
    return (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()


async def _live_sessions(db, user_id) -> int:
    stmt = select(func.count()).select_from(RefreshToken).where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
    return (await db.execute(stmt)).scalar_one()


# ------------------------------------------------------------------------------------------------ profile


async def test_a_user_renames_themselves(client: AsyncClient):
    headers = await auth_headers(client, "rename@example.com")

    response = await client.patch("/auth/me", json={"name": "  Priya Sharma "}, headers=headers)

    assert response.status_code == 200
    assert response.json()["name"] == "Priya Sharma"
    assert response.json()["has_password"] is True
    assert (await client.get("/auth/me", headers=headers)).json()["name"] == "Priya Sharma"


async def test_a_blank_name_or_an_anonymous_call_is_refused(client: AsyncClient):
    headers = await auth_headers(client, "blank@example.com")
    assert (await client.patch("/auth/me", json={"name": ""}, headers=headers)).status_code == 400
    assert (await client.patch("/auth/me", json={"name": "X"})).status_code == 401


async def test_the_email_cannot_be_changed_through_the_profile(client: AsyncClient):
    headers = await auth_headers(client, "keepmail@example.com")
    body = (await client.patch("/auth/me", json={"name": "K", "email": "other@example.com"}, headers=headers)).json()
    assert body["email"] == "keepmail@example.com"


# ----------------------------------------------------------------------------------------------- password


async def test_changing_the_password_needs_the_current_one(client: AsyncClient, db_session, outbox):
    headers = await auth_headers(client, "pw-wrong@example.com")

    response = await client.post(
        "/auth/me/password", json={"current_password": "nope-nope", "new_password": "NewStrong456"}, headers=headers
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "reauthentication_failed"
    assert (await client.post("/auth/login", json={"email": "pw-wrong@example.com", "password": PASSWORD})).status_code == 200
    assert outbox.sent == [] or all(t != "password_changed" for t, _ in outbox.sent)


async def test_changing_the_password_signs_out_every_other_session(client: AsyncClient, db_session, outbox):
    email = "pw-change@example.com"
    headers = await auth_headers(client, email)
    other_device = (await client.post("/auth/login", json={"email": email, "password": PASSWORD})).json()["refresh_token"]
    user = await _user(db_session, email)
    assert await _live_sessions(db_session, user.id) == 2

    response = await client.post(
        "/auth/me/password", json={"current_password": PASSWORD, "new_password": "NewStrong456"}, headers=headers
    )

    assert response.status_code == 200
    assert response.json()["refresh_token"], "this device gets a fresh session"
    assert await _live_sessions(db_session, user.id) == 1
    assert (await client.post("/auth/refresh", json={"refresh_token": other_device})).status_code == 401
    assert (await client.post("/auth/login", json={"email": email, "password": PASSWORD})).status_code == 401
    assert (await client.post("/auth/login", json={"email": email, "password": "NewStrong456"})).status_code == 200
    assert ("password_changed", email) in outbox.sent


async def test_a_google_only_account_has_no_password_to_change(client: AsyncClient, db_session):
    user = User(email="g-pw@example.com", name="G", hashed_password=None)
    db_session.add(user)
    await db_session.flush()
    headers = {"Authorization": f"Bearer {create_access_token(user.id)}"}

    assert (await client.get("/auth/me", headers=headers)).json()["has_password"] is False
    response = await client.post("/auth/me/password", json={"current_password": "x", "new_password": "NewStrong456"}, headers=headers)

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "no_password_set"


# ------------------------------------------------------------------------------------------------- delete


async def test_deleting_the_account_requires_the_password(client: AsyncClient, db_session):
    headers = await auth_headers(client, "del-wrong@example.com")

    no_password = await client.request("DELETE", "/auth/me", json={}, headers=headers)
    wrong = await client.request("DELETE", "/auth/me", json={"password": "wrong-pass"}, headers=headers)
    email_only = await client.request("DELETE", "/auth/me", json={"confirm_email": "del-wrong@example.com"}, headers=headers)

    assert [r.status_code for r in (no_password, wrong, email_only)] == [400, 400, 400]
    assert await _user(db_session, "del-wrong@example.com") is not None


async def test_deleting_the_account_erases_everything_and_ends_the_session(client: AsyncClient, db_session, tmp_path, monkeypatch):
    storage = DocumentStorage(tmp_path / "docs")
    monkeypatch.setattr("app.modules.auth.deps.default_storage", lambda: storage)
    person = await make_person(client, db_session, "del-all@example.com", storage)
    login = await client.post("/auth/login", json={"email": "del-all@example.com", "password": PASSWORD})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    response = await client.request("DELETE", "/auth/me", json={"password": PASSWORD}, headers=headers)

    assert response.status_code == 204
    for table, (model, condition) in owned(person).items():
        left = (await db_session.execute(select(func.count()).select_from(model).where(condition))).scalar_one()
        assert left == 0, f"{table} still has {left} row(s)"
    assert (await client.get("/auth/me", headers=headers)).status_code == 401
    refresh = await client.post("/auth/refresh", json={"refresh_token": login.json()["refresh_token"]})
    assert refresh.status_code == 401


async def test_deleting_with_the_cookie_transport_clears_the_session_cookie(client: AsyncClient, db_session):
    email = "del-cookie@example.com"
    await client.post("/auth/signup", json={"name": "C", "email": email, "password": PASSWORD})
    login = await client.post("/auth/login", json={"email": email, "password": PASSWORD, "remember": True}, headers=COOKIE_HEADERS)
    headers = {"Authorization": f"Bearer {login.json()['access_token']}", **COOKIE_HEADERS}

    response = await client.request("DELETE", "/auth/me", json={"password": PASSWORD}, headers=headers)

    assert response.status_code == 204
    cleared = {}
    for raw in response.headers.get_list("set-cookie"):
        jar = SimpleCookie()
        jar.load(raw)
        cleared.update({name: morsel for name, morsel in jar.items()})
    assert cleared[settings.AUTH_COOKIE_NAME].value == ""
    assert await _user(db_session, email) is None


async def test_a_google_only_account_confirms_deletion_by_typing_its_email(client: AsyncClient, db_session):
    user = User(email="g-del@example.com", name="G", hashed_password=None)
    db_session.add(user)
    await db_session.flush()
    headers = {"Authorization": f"Bearer {create_access_token(user.id)}"}

    wrong = await client.request("DELETE", "/auth/me", json={"confirm_email": "someone@example.com"}, headers=headers)
    assert wrong.status_code == 400
    assert await _user(db_session, "g-del@example.com") is not None

    ok = await client.request("DELETE", "/auth/me", json={"confirm_email": " G-Del@Example.com "}, headers=headers)
    assert ok.status_code == 204
    assert await _user(db_session, "g-del@example.com") is None


# ------------------------------------------------------------------------------------------------- export


def test_every_erased_table_is_exported_or_left_out_with_a_reason():
    assert set(EXPORTED) | set(NOT_EXPORTED) == set(ERASED)
    assert not set(EXPORTED) & set(NOT_EXPORTED)
    assert all(reason.strip() for reason in NOT_EXPORTED.values())


def test_rows_drop_secrets_and_decode_json_columns():
    user = User(email="a@example.com", name="A", hashed_password="$2b$secret")
    row = row_to_dict(user)
    assert "hashed_password" not in row and row["email"] == "a@example.com"

    from app.agents_platform.history.models import AssistantMessage

    message = AssistantMessage(conversation_id="c", user_id=user.id, household_id="h", question="q", answer_json='{"text": "hi"}', route="v2", confidence="high")
    assert row_to_dict(message)["answer"] == {"text": "hi"}
    assert "user_id" not in row_to_dict(message)


async def test_the_export_holds_everything_of_the_user_and_nothing_of_anyone_else(client: AsyncClient, db_session, tmp_path):
    storage = DocumentStorage(tmp_path / "docs")
    me = await make_person(client, db_session, "export-me@example.com", storage)
    await make_person(client, db_session, "export-other@example.com", storage)
    login = await client.post("/auth/login", json={"email": "export-me@example.com", "password": PASSWORD})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    response = await client.get("/auth/me/export", headers=headers)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert response.headers["content-disposition"].startswith("attachment; filename=\"volta-my-data-")
    assert response.headers["cache-control"] == "no-store"
    data = json.loads(response.content)
    text = response.text
    assert "export-other@example.com" not in text
    for secret in ("hashed_password", "token_hash", "storage_key", "embedding_json"):
        assert secret not in text
    assert data["profile"]["email"] == "export-me@example.com"
    assert data["profile"]["sign_in_methods"] == ["password", "google"]
    prefs = data["notification_preferences"]
    assert prefs["email_reports"] is True
    assert prefs["quiet_start"] == "22:00" and prefs["quiet_end"] == "07:00"
    assert prefs["categories"] == {"updates": {"in_app": True, "email": False}}
    [home] = data["homes"]
    assert home["household_id"] == me.household_id
    assert home["battery"] and home["grid"] and home["grid"]["tariff_type"]
    assert {a["appliance_key"] for a in home["appliances"]} == {"fridge", "heater"}
    assert [m["text"] for m in data["memory"]] == ["I run the washing machine after 11 am"]
    [conversation] = data["conversations"]
    assert conversation["id"] == me.conversation_id
    assert [f["rating"] for f in conversation["feedback"]] == ["down"]
    assert conversation["messages"][0]["question"] == "how much solar today?"
    [document] = data["documents"]
    assert document["title"] == "My bill" and document["bill_extraction"] is not None
    assert data["automations"]["rules"] and data["automations"]["legacy_rules"][0]["name"] == "old rule"
    assert data["recommendations"] and data["reports"] and data["notifications"]
    assert data["device_actions"][0]["id"] == me.proposal_id
    assert data["support_requests"][0]["subject"] == "Help"
    [activity] = data["ai_client_activity"]
    assert activity["household_id"] == me.household_id and activity["tool"] == "search_knowledge"
    assert activity["arg_keys"] == ["query"] and len(activity["args_digest"]) == 64
    assert "my bill" not in json.dumps(activity)  # the call's arguments are never stored, so never exported


async def test_the_export_needs_a_signed_in_user(client: AsyncClient):
    assert (await client.get("/auth/me/export")).status_code == 401
