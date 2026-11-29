"""The public contact form: `POST /support/contact` stores a request, emails support and the sender, and resists spam."""
import re

import pytest
from sqlalchemy import select

from app.core.config import settings
from app.models.user import User
from app.modules.auth.deps import get_mail_port
from app.modules.support.models import SupportRequest
from app.modules.support.service import new_reference
from main import app

from tests.test_account_emails import Outbox, login_headers, signup

REFERENCE = re.compile(r"^VLT-[ABCDEFGHJKMNPQRSTUVWXYZ23456789]{6}$")

FORM = {
    "name": "  Anika   Sharma ",
    "email": "anika@example.com",
    "topic": "bills",
    "subject": "My bill looks high",
    "message": "  My October bill is ₹2,100 higher than Volta's import numbers suggest.  ",
}


@pytest.fixture
def outbox(client):
    box = Outbox()
    app.dependency_overrides[get_mail_port] = lambda: box
    return box


@pytest.fixture
def inbox(monkeypatch):
    monkeypatch.setattr(settings, "SUPPORT_INBOX_EMAIL", "support@volta.example")
    return "support@volta.example"


async def rows(db_session):
    return list((await db_session.execute(select(SupportRequest))).scalars())


async def test_a_request_is_stored_with_a_reference_and_cleaned_text(client, outbox, inbox, db_session):
    response = await client.post("/support/contact", json=FORM)

    assert response.status_code == 201, response.text
    body = response.json()
    assert REFERENCE.match(body["reference"]) and body["created_at"]
    [row] = await rows(db_session)
    assert row.reference == body["reference"]
    assert (row.name, row.subject, row.topic, row.status, row.user_id) == ("Anika Sharma", "My bill looks high", "bills", "open", None)
    assert row.message == "My October bill is ₹2,100 higher than Volta's import numbers suggest."


async def test_support_and_the_sender_are_each_emailed_once(client, outbox, inbox):
    reference = (await client.post("/support/contact", json=FORM)).json()["reference"]

    [(_, to_support, team)] = outbox.of("support_request")
    assert to_support == inbox
    assert team["reference"] == reference and team["email"] == "anika@example.com"
    assert team["topic"] == "Bills and tariff" and team["account"] == "no"

    [(_, to_sender, ack)] = outbox.of("support_ack")
    assert to_sender == "anika@example.com"
    assert ack == {"reference": reference, "topic": "Bills and tariff", "reply_time": settings.SUPPORT_REPLY_TIME}


async def test_without_a_support_inbox_the_request_is_kept_and_only_the_sender_is_emailed(client, outbox, db_session, monkeypatch):
    monkeypatch.setattr(settings, "SUPPORT_INBOX_EMAIL", "")

    response = await client.post("/support/contact", json=FORM)

    assert response.status_code == 201
    assert len(await rows(db_session)) == 1
    assert [m[0] for m in outbox.sent] == ["support_ack"]


async def test_a_signed_in_sender_is_linked_to_their_account(client, outbox, inbox, db_session):
    await signup(client)
    headers = await login_headers(client)
    outbox.sent.clear()

    response = await client.post("/support/contact", json=FORM, headers=headers)

    assert response.status_code == 201
    user = (await db_session.execute(select(User).where(User.email == "meera@example.com"))).scalar_one()
    [row] = await rows(db_session)
    assert row.user_id == user.id
    assert outbox.of("support_request")[0][2]["account"] == "yes"


async def test_a_filled_honeypot_looks_like_success_but_stores_and_sends_nothing(client, outbox, inbox, db_session):
    response = await client.post("/support/contact", json={**FORM, "website": "http://spam.example"})

    assert response.status_code == 201
    assert REFERENCE.match(response.json()["reference"])
    assert await rows(db_session) == []
    assert outbox.sent == []


@pytest.mark.parametrize(
    "field, value",
    [
        ("name", "A"),
        ("email", "not-an-email"),
        ("topic", "lottery"),
        ("subject", "Hi"),
        ("message", "too short"),
        ("message", "x" * 5001),
    ],
)
async def test_invalid_fields_are_refused(client, outbox, db_session, field, value):
    response = await client.post("/support/contact", json={**FORM, field: value})

    assert response.status_code == 400, response.text
    assert await rows(db_session) == []
    assert outbox.sent == []


async def test_the_form_is_rate_limited_per_client(client, outbox, monkeypatch):
    limit = int(settings.RATE_LIMIT_CONTACT.split("/")[0])
    for _ in range(limit):
        assert (await client.post("/support/contact", json=FORM)).status_code == 201

    assert (await client.post("/support/contact", json=FORM)).status_code == 429


def test_references_avoid_characters_that_are_easy_to_misread():
    for _ in range(200):
        reference = new_reference()
        assert REFERENCE.match(reference)
        assert not set(reference[4:]) & set("0O1IL")
