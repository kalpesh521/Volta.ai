"""Account emails over HTTP: welcome and verification, password reset and change, preferences, one-click unsubscribe."""
import logging
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit

import pytest
from sqlalchemy import select

from app.core.config import settings
from app.core.security import generate_opaque_token, hash_token
from app.models.email_verification_token import EmailVerificationToken
from app.models.user import User
from app.modules.auth.deps import get_mail_port
from app.modules.auth.oauth.base import OAuthUserInfo
from app.modules.auth.repositories.email_verification_repository import EmailVerificationRepository
from app.modules.auth.repositories.user_repository import UserRepository
from app.modules.mail.unsubscribe import sign_unsubscribe, verify_unsubscribe
from main import app

from tests.test_oauth import FakeGoogleClient
from app.core.deps import get_google_oauth_client


class Outbox:
    """Stands in for the mail port: records what the service asked to send."""

    def __init__(self):
        self.sent: list[tuple[str, str, dict]] = []

    def send(self, template, to, **context):
        self.sent.append((template, to, context))
        return "queued"

    def of(self, template):
        return [m for m in self.sent if m[0] == template]


@pytest.fixture
def outbox(client):
    box = Outbox()
    app.dependency_overrides[get_mail_port] = lambda: box
    return box


def token_from(url: str) -> str:
    return parse_qs(urlsplit(url).query)["token"][0]


PAYLOAD = {"name": "Meera Rao", "email": "meera@example.com", "password": "StrongPass123"}


async def signup(client, payload=PAYLOAD):
    response = await client.post("/auth/signup", json=payload)
    assert response.status_code == 201, response.text
    return response


async def login_headers(client, payload=PAYLOAD):
    token = (await client.post("/auth/login", json={"email": payload["email"], "password": payload["password"]})).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


# ---------------------------------------------------------------------------------------------- welcome and verify


async def test_signup_sends_one_welcome_email_with_a_working_verification_link(client, outbox, db_session):
    response = await signup(client)
    assert response.json()["email_verified"] is False and response.json()["email_reports_enabled"] is True

    [(template, to, ctx)] = outbox.sent
    assert (template, to, ctx["name"]) == ("welcome_verify", "meera@example.com", "Meera Rao")
    assert ctx["verify_url"].startswith(settings.FRONTEND_URL.rstrip("/") + settings.EMAIL_VERIFY_URL_PATH + "?token=")
    assert ctx["expires_hours"] == str(settings.EMAIL_VERIFICATION_TOKEN_EXPIRE_HOURS)

    raw = token_from(ctx["verify_url"])
    stored = (await db_session.execute(select(EmailVerificationToken))).scalars().all()
    assert [t.token_hash for t in stored] == [hash_token(raw)], "only the hash is stored, never the token"


async def test_with_welcomes_switched_off_the_signup_email_is_just_the_verification(client, outbox, monkeypatch):
    monkeypatch.setattr(settings, "EMAIL_SEND_WELCOME", False)
    await signup(client)
    assert [m[0] for m in outbox.sent] == ["email_verification"]


async def test_a_failed_signup_sends_nothing(client, outbox):
    await signup(client)
    outbox.sent.clear()
    again = await client.post("/auth/signup", json=PAYLOAD)
    assert again.status_code == 409 and outbox.sent == []


async def test_the_emailed_link_verifies_the_address_once(client, outbox):
    await signup(client)
    raw = token_from(outbox.sent[0][2]["verify_url"])

    assert (await client.post("/auth/email-verification/confirm", json={"token": raw})).status_code == 204
    me = (await client.get("/auth/me", headers=await login_headers(client))).json()
    assert me["email_verified"] is True

    reused = await client.post("/auth/email-verification/confirm", json={"token": raw})
    assert reused.status_code == 401 and reused.json()["error"]["code"] == "invalid_token"


async def test_an_unknown_or_expired_verification_token_is_refused(client, outbox, db_session):
    await signup(client)
    assert (await client.post("/auth/email-verification/confirm", json={"token": "nope"})).status_code == 401

    user = await UserRepository(db_session).get_by_email("meera@example.com")
    raw = generate_opaque_token()
    await EmailVerificationRepository(db_session).create(user.id, hash_token(raw), datetime.now(timezone.utc) - timedelta(minutes=1))
    expired = await client.post("/auth/email-verification/confirm", json={"token": raw})
    assert expired.status_code == 401
    await db_session.refresh(user)
    assert user.email_verified is False


async def test_a_signed_in_user_can_ask_for_a_fresh_link_until_verified(client, outbox):
    await signup(client)
    headers = await login_headers(client)
    outbox.sent.clear()

    assert (await client.post("/auth/email-verification/request", headers=headers)).status_code == 204
    [(template, to, ctx)] = outbox.sent
    assert (template, to) == ("email_verification", "meera@example.com")

    await client.post("/auth/email-verification/confirm", json={"token": token_from(ctx["verify_url"])})
    outbox.sent.clear()
    assert (await client.post("/auth/email-verification/request", headers=headers)).status_code == 204
    assert outbox.sent == [], "an address that is already verified is not emailed again"


async def test_asking_for_a_verification_link_needs_a_login_and_is_rate_limited(client, outbox):
    assert (await client.post("/auth/email-verification/request")).status_code in (401, 403)
    await signup(client)
    headers = await login_headers(client)
    codes = [(await client.post("/auth/email-verification/request", headers=headers)).status_code for _ in range(5)]
    assert codes[:3] == [204, 204, 204] and 429 in codes[3:]


# --------------------------------------------------------------------------------------------------- password reset


async def test_a_reset_request_emails_a_link_that_resets_the_password(client, outbox):
    await signup(client)
    outbox.sent.clear()

    assert (await client.post("/auth/password-reset/request", json={"email": PAYLOAD["email"]})).status_code == 204
    [(template, to, ctx)] = outbox.sent
    assert (template, to) == ("password_reset", "meera@example.com")
    assert ctx["reset_url"].startswith(settings.FRONTEND_URL.rstrip("/") + settings.PASSWORD_RESET_URL_PATH + "?token=")
    assert ctx["expires_minutes"] == str(settings.PASSWORD_RESET_TOKEN_EXPIRE_MINUTES)

    confirm = await client.post("/auth/password-reset/confirm", json={"token": token_from(ctx["reset_url"]), "new_password": "BrandNewPass456"})
    assert confirm.status_code == 204
    assert (await client.post("/auth/login", json={"email": PAYLOAD["email"], "password": "BrandNewPass456"})).status_code == 200
    assert (await client.post("/auth/login", json=PAYLOAD)).status_code == 401


async def test_a_password_change_is_announced_by_email_so_a_stranger_cannot_do_it_silently(client, outbox):
    await signup(client)
    await client.post("/auth/password-reset/request", json={"email": PAYLOAD["email"]})
    token = token_from(outbox.of("password_reset")[0][2]["reset_url"])
    outbox.sent.clear()

    await client.post("/auth/password-reset/confirm", json={"token": token, "new_password": "BrandNewPass456"})

    assert [(m[0], m[1]) for m in outbox.sent] == [("password_changed", "meera@example.com")]
    again = await client.post("/auth/password-reset/confirm", json={"token": token, "new_password": "AnotherPass789"})
    assert again.status_code == 401 and outbox.of("password_changed") == outbox.sent, "a refused reset announces nothing"


async def test_an_unknown_address_gets_the_same_answer_and_no_email(client, outbox):
    await signup(client)
    outbox.sent.clear()
    known = await client.post("/auth/password-reset/request", json={"email": PAYLOAD["email"]})
    unknown = await client.post("/auth/password-reset/request", json={"email": "nobody@example.com"})
    assert known.status_code == unknown.status_code == 204 and known.content == unknown.content
    assert [m[1] for m in outbox.sent] == ["meera@example.com"], "no email goes to an address that has no account"


async def test_the_reset_token_is_never_printed_or_logged(client, outbox, capsys, caplog):
    await signup(client)
    with caplog.at_level(logging.DEBUG):
        await client.post("/auth/password-reset/request", json={"email": PAYLOAD["email"]})
    token = token_from(outbox.of("password_reset")[0][2]["reset_url"])
    captured = capsys.readouterr()
    assert token not in captured.out + captured.err + caplog.text, "the link is a credential: it goes only into the email"
    assert "simulated email" not in captured.out


async def test_without_a_mailer_the_reset_request_still_answers_204_and_says_so_in_the_log(client, db_session, caplog):
    from app.modules.auth.repositories.password_reset_repository import PasswordResetRepository
    from app.modules.auth.repositories.refresh_token_repository import RefreshTokenRepository
    from app.modules.auth.service import AuthService
    from app.modules.auth.token_service import TokenService

    await signup(client)
    service = AuthService(UserRepository(db_session), TokenService(RefreshTokenRepository(db_session)), PasswordResetRepository(db_session))
    with caplog.at_level(logging.WARNING, logger="volta.auth"):
        await service.request_password_reset(PAYLOAD["email"])
    assert "no mailer" in caplog.text


# ---------------------------------------------------------------------------------------------------- preferences


async def test_email_preferences_default_on_and_can_be_switched_off_and_on(client, outbox):
    await signup(client)
    headers = await login_headers(client)

    assert (await client.get("/auth/me/email-preferences", headers=headers)).json() == {"reports": True, "email_verified": False}
    off = await client.put("/auth/me/email-preferences", json={"reports": False}, headers=headers)
    assert off.json() == {"reports": False, "email_verified": False}
    assert (await client.get("/auth/me/email-preferences", headers=headers)).json()["reports"] is False
    assert (await client.put("/auth/me/email-preferences", json={"reports": True}, headers=headers)).json()["reports"] is True


async def test_preferences_need_a_login(client):
    assert (await client.get("/auth/me/email-preferences")).status_code in (401, 403)
    assert (await client.put("/auth/me/email-preferences", json={"reports": False})).status_code in (401, 403)


# ---------------------------------------------------------------------------------------------------- unsubscribe


async def make_user(client, db_session) -> User:
    await signup(client)
    return await UserRepository(db_session).get_by_email(PAYLOAD["email"])


async def test_the_unsubscribe_page_changes_nothing_so_a_mail_scanner_cannot_unsubscribe_anyone(client, db_session):
    user = await make_user(client, db_session)
    page = await client.get("/auth/email/unsubscribe", params={"token": sign_unsubscribe(user.id)})
    assert page.status_code == 200 and "<form method=post" in page.text and "form-action 'self'" in page.headers["content-security-policy"]
    await db_session.refresh(user)
    assert user.email_reports_enabled is True


async def test_the_one_click_post_turns_report_emails_off_without_a_login(client, db_session):
    user = await make_user(client, db_session)
    response = await client.post("/auth/email/unsubscribe", params={"token": sign_unsubscribe(user.id)})
    assert response.status_code == 204
    await db_session.refresh(user)
    assert user.email_reports_enabled is False and user.is_active is True
    assert (await client.post("/auth/email/unsubscribe", params={"token": sign_unsubscribe(user.id)})).status_code == 204, "idempotent"


@pytest.mark.parametrize("mangle", [
    lambda t: t[:-2] + ("AA" if not t.endswith("AA") else "BB"),   # a changed signature
    lambda t: "x" + t,                                             # a changed payload
    lambda t: t.split(".")[0],                                      # no signature
    lambda t: "garbage-garbage-garbage",
])
async def test_a_tampered_unsubscribe_token_is_refused_and_changes_nothing(client, db_session, mangle):
    user = await make_user(client, db_session)
    response = await client.post("/auth/email/unsubscribe", params={"token": mangle(sign_unsubscribe(user.id))})
    assert response.status_code == 400 and response.json()["error"]["code"] == "invalid_unsubscribe_token"
    await db_session.refresh(user)
    assert user.email_reports_enabled is True


async def test_an_unsubscribe_token_for_a_user_who_no_longer_exists_is_refused(client):
    response = await client.post("/auth/email/unsubscribe", params={"token": sign_unsubscribe(uuid.uuid4())})
    assert response.status_code == 400


def test_an_unsubscribe_token_cannot_be_used_as_an_access_token_and_follows_the_secret(monkeypatch):
    from app.core.security import decode_token
    import jwt

    user_id = uuid.uuid4()
    token = sign_unsubscribe(user_id)
    with pytest.raises(jwt.PyJWTError):
        decode_token(token)
    assert verify_unsubscribe(token) == (user_id, "reports")
    monkeypatch.setattr(settings, "JWT_SECRET_KEY", "a-different-secret")
    assert verify_unsubscribe(token) is None, "rotating the secret invalidates old links"
    with pytest.raises(ValueError):
        sign_unsubscribe(user_id, "something-else")


# ------------------------------------------------------------------------------------------------------- Google


async def test_a_new_google_user_gets_a_welcome_and_a_verified_address(client, outbox, db_session):
    info = OAuthUserInfo(provider="google", provider_user_id="g-1", email="gina@example.com", email_verified=True, name="Gina")
    app.dependency_overrides[get_google_oauth_client] = lambda: FakeGoogleClient(info)
    client.cookies.set("oauth_state", "s")
    response = await client.get("/auth/google/callback", params={"code": "c", "state": "s"}, follow_redirects=False)
    assert response.status_code in (200, 302, 307)

    [(template, to, ctx)] = outbox.sent
    assert (template, to, ctx["name"]) == ("welcome", "gina@example.com", "Gina")
    user = await UserRepository(db_session).get_by_email("gina@example.com")
    assert user.email_verified is True


async def test_linking_google_to_an_existing_account_verifies_it_only_when_google_vouches(client, outbox, db_session):
    await signup(client)
    outbox.sent.clear()
    info = OAuthUserInfo(provider="google", provider_user_id="g-2", email=PAYLOAD["email"], email_verified=True, name="Meera")
    app.dependency_overrides[get_google_oauth_client] = lambda: FakeGoogleClient(info)
    client.cookies.set("oauth_state", "s")
    await client.get("/auth/google/callback", params={"code": "c", "state": "s"}, follow_redirects=False)

    user = await UserRepository(db_session).get_by_email(PAYLOAD["email"])
    assert user.email_verified is True and outbox.sent == [], "an existing account is not welcomed a second time"


async def test_a_password_reset_signs_every_device_out(client, outbox):
    await signup(client)
    login = await client.post("/auth/login", json=PAYLOAD)
    old_refresh = login.json()["refresh_token"]
    await client.post("/auth/password-reset/request", json={"email": PAYLOAD["email"]})
    token = token_from(outbox.of("password_reset")[0][2]["reset_url"])

    assert (await client.post("/auth/password-reset/confirm", json={"token": token, "new_password": "BrandNewPass456"})).status_code == 204
    refreshed = await client.post("/auth/refresh", json={"refresh_token": old_refresh})
    assert refreshed.status_code == 401, "a session opened before the reset must not survive it"
