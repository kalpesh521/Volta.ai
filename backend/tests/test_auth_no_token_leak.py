"""
B-09 regression: one-time tokens (password reset, email verification) never reach stdout or a log.

The flows run over HTTP with a mailer that renders and "sends" each message inline through the real console provider, the
development fallback that writes emails to the log. The token is read from what the service handed the mailer, then looked
for in everything printed or logged.
"""
import logging
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from app.core.config import Settings, settings
from app.modules.auth.deps import get_mail_port
from app.modules.mail.message import EmailMessage
from app.modules.mail.providers import (
    REDACTED,
    ConsoleProvider,
    build_provider,
    console_links_allowed,
    redact_link_tokens,
)
from app.modules.mail.sender import deliver_templated
from main import app

PAYLOAD = {"name": "Meera Rao", "email": "meera@example.com", "password": "StrongPass123"}


class ConsoleOutbox:
    """The mail port, delivering straight away through whatever provider the settings pick (the console one here)."""

    def __init__(self):
        self.sent: list[tuple[str, str, dict]] = []
        self.outcomes: list[str] = []

    def send(self, template, to, **context):
        self.sent.append((template, to, context))
        self.outcomes.append(deliver_templated(template, to, context, "test-message-id"))
        return "queued"

    def link(self, template: str, key: str) -> str:
        return [ctx for name, _, ctx in self.sent if name == template][-1][key]


@pytest.fixture
def outbox(client, monkeypatch):
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "console")
    monkeypatch.setattr(settings, "EMAIL_CONSOLE_SHOW_LINKS", False)
    box = ConsoleOutbox()
    app.dependency_overrides[get_mail_port] = lambda: box
    return box


def token_from(url: str) -> str:
    return parse_qs(urlsplit(url).query)["token"][0]


def assert_not_leaked(token: str, capsys, caplog) -> None:
    captured = capsys.readouterr()
    assert len(token) >= 20
    for where, text in (("stdout", captured.out), ("stderr", captured.err), ("logs", caplog.text)):
        assert token not in text, f"a one-time token appeared in {where}"
    app_logs = "\n".join(r.getMessage() for r in caplog.records if r.name.startswith("volta"))
    assert PAYLOAD["email"] not in app_logs, "the app's own logs mask the recipient address"


async def signup(client):
    response = await client.post("/auth/signup", json=PAYLOAD)
    assert response.status_code == 201, response.text


async def test_forgot_password_and_reset_never_print_or_log_the_token(client, outbox, capsys, caplog):
    await signup(client)
    with caplog.at_level(logging.DEBUG):
        assert (await client.post("/auth/password-reset/request", json={"email": PAYLOAD["email"]})).status_code == 204
        token = token_from(outbox.link("password_reset", "reset_url"))
        confirm = await client.post("/auth/password-reset/confirm", json={"token": token, "new_password": "BrandNewPass456"})

    assert confirm.status_code == 204, "the flow still works"
    assert outbox.outcomes and set(outbox.outcomes) == {"sent"}, "the console provider really rendered and 'sent' the mail"
    assert "EMAIL (console provider" in caplog.text and f"token={REDACTED}" in caplog.text
    assert_not_leaked(token, capsys, caplog)
    assert (await client.post("/auth/login", json={"email": PAYLOAD["email"], "password": "BrandNewPass456"})).status_code == 200


async def test_email_verification_never_prints_or_logs_the_token(client, outbox, capsys, caplog):
    with caplog.at_level(logging.DEBUG):
        await signup(client)
        first = token_from(outbox.link("welcome_verify", "verify_url"))
        login = await client.post("/auth/login", json={"email": PAYLOAD["email"], "password": PAYLOAD["password"]})
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
        assert (await client.post("/auth/email-verification/request", headers=headers)).status_code == 204
        fresh = token_from(outbox.link("email_verification", "verify_url"))
        confirm = await client.post("/auth/email-verification/confirm", json={"token": fresh})

    assert confirm.status_code == 204, "the flow still works"
    me = await client.get("/auth/me", headers=headers)
    assert me.json()["email_verified"] is True
    assert f"token={REDACTED}" in caplog.text
    for token in (first, fresh):
        assert_not_leaked(token, capsys, caplog)


async def test_without_a_mailer_the_reset_log_names_the_user_id_only(client, db_session, capsys, caplog, monkeypatch):
    from app.modules.auth.repositories.password_reset_repository import PasswordResetRepository
    from app.modules.auth.repositories.refresh_token_repository import RefreshTokenRepository
    from app.modules.auth.repositories.user_repository import UserRepository
    from app.modules.auth.service import AuthService
    from app.modules.auth.token_service import TokenService
    import app.modules.auth.service as service_module

    issued: list[str] = []
    real = service_module.generate_opaque_token
    monkeypatch.setattr(service_module, "generate_opaque_token", lambda: issued.append(real()) or issued[-1])
    await signup(client)
    user = await UserRepository(db_session).get_by_email(PAYLOAD["email"])
    service = AuthService(UserRepository(db_session), TokenService(RefreshTokenRepository(db_session)), PasswordResetRepository(db_session))
    issued.clear()
    with caplog.at_level(logging.DEBUG):
        await service.request_password_reset(PAYLOAD["email"])

    assert len(issued) == 1
    assert "no mailer" in caplog.text and str(user.id) in caplog.text
    assert_not_leaked(issued[0], capsys, caplog)


# ------------------------------------------------------------------------------------------------ the console provider


def test_redaction_covers_every_token_link_and_leaves_the_rest():
    text = "Reset: https://app.example/reset-password?token=abc.DEF-123_x\nOff: https://api.example/u?scope=r&token=zz%3D9 bye"
    out = redact_link_tokens(text)
    assert "abc.DEF-123_x" not in out and "zz%3D9" not in out
    assert out.count(f"token={REDACTED}") == 2 and "scope=r&" in out and out.endswith(" bye")


def test_the_console_provider_shows_links_only_when_asked(caplog):
    message = EmailMessage(to="meera@example.com", subject="Reset", text="https://x.example/reset-password?token=SECRET123")
    with caplog.at_level(logging.WARNING, logger="volta.mail.console"):
        ConsoleProvider().send(message)
    assert "SECRET123" not in caplog.text and "m***@example.com" in caplog.text
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="volta.mail.console"):
        ConsoleProvider(show_links=True).send(message)
    assert "token=SECRET123" in caplog.text


def test_the_show_links_switch_defaults_off_and_is_ignored_in_production():
    assert Settings(_env_file=None).EMAIL_CONSOLE_SHOW_LINKS is False
    assert not console_links_allowed(Settings(_env_file=None, EMAIL_PROVIDER="console"))
    assert console_links_allowed(Settings(_env_file=None, EMAIL_PROVIDER="console", EMAIL_CONSOLE_SHOW_LINKS=True))
    prod = Settings(_env_file=None, EMAIL_PROVIDER="console", EMAIL_CONSOLE_SHOW_LINKS=True, ENVIRONMENT="production")
    assert not console_links_allowed(prod) and build_provider(prod) is None


def test_the_api_refuses_to_start_in_production_with_links_shown():
    source = (Path(__file__).resolve().parents[1] / "app" / "main.py").read_text()
    assert "if settings.EMAIL_CONSOLE_SHOW_LINKS:" in source and "EMAIL_CONSOLE_SHOW_LINKS must be false" in source


def test_no_print_call_remains_in_auth_or_mail_request_paths():
    root = Path(__file__).resolve().parents[1] / "app" / "modules"
    files = list((root / "auth").rglob("*.py")) + [p for p in (root / "mail").glob("*.py") if p.name != "__main__.py"]
    offenders = [str(p) for p in files if "print(" in p.read_text()]
    assert offenders == []
