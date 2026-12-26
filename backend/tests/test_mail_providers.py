"""Resend and SendGrid providers: request shape, error mapping, provider choice. No network: httpx's mock transport."""
import json
import logging

import httpx
import pytest

from app.core.config import Settings
from app.modules.mail.message import (
    EmailMessage,
    PermanentEmailError,
    RecoverableEmailError,
    mask_address,
    split_address,
)
from app.modules.mail.providers import (
    ConsoleProvider,
    ResendProvider,
    SendGridProvider,
    build_provider,
    email_configured,
    resolved_provider_name,
)

MESSAGE = EmailMessage(
    to="meera@example.com", subject="Hello", text="plain body", html="<p>html body</p>",
    headers={"List-Unsubscribe": "<https://x.example/u>"}, category="password_reset", message_id="abc123",
)


def cfg(**kw) -> Settings:
    return Settings(_env_file=None, **kw)


def client_for(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


class Recorder:
    def __init__(self, status=200, body=None, headers=None):
        self.requests: list[httpx.Request] = []
        self._status, self._body, self._headers = status, body if body is not None else {"id": "prov-1"}, headers or {}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return httpx.Response(self._status, json=self._body, headers=self._headers)

    @property
    def sent(self) -> dict:
        return json.loads(self.requests[-1].content)


# --------------------------------------------------------------------------------------------------------- Resend


def test_resend_posts_the_message_with_a_bearer_key_and_an_idempotency_key():
    rec = Recorder()
    provider = ResendProvider("re_SECRET", "Suryaa <alerts@example.com>", reply_to="help@example.com", client=client_for(rec))

    provider_id = provider.send(MESSAGE)

    request = rec.requests[0]
    assert str(request.url) == "https://api.resend.com/emails"
    assert request.headers["Authorization"] == "Bearer re_SECRET"
    assert request.headers["Idempotency-Key"] == "abc123"
    assert rec.sent == {
        "from": "Suryaa <alerts@example.com>", "to": ["meera@example.com"], "subject": "Hello", "text": "plain body",
        "html": "<p>html body</p>", "reply_to": "help@example.com", "headers": {"List-Unsubscribe": "<https://x.example/u>"},
        "tags": [{"name": "category", "value": "password_reset"}],
    }
    assert provider_id == "prov-1"


def test_resend_omits_what_the_message_does_not_have():
    rec = Recorder()
    ResendProvider("k", "a@example.com", client=client_for(rec)).send(EmailMessage(to="x@example.com", subject="s", text="t"))
    assert set(rec.sent) == {"from", "to", "subject", "text"}
    assert "Idempotency-Key" not in rec.requests[0].headers


def test_resend_tag_values_are_made_safe():
    rec = Recorder()
    ResendProvider("k", "a@example.com", client=client_for(rec)).send(EmailMessage(to="x@example.com", subject="s", text="t", category="rule notice/1 é"))
    assert rec.sent["tags"][0]["value"] == "rule_notice_1__"


# ------------------------------------------------------------------------------------------------------- SendGrid


def test_sendgrid_posts_the_v3_shape_with_text_first_and_a_split_sender():
    rec = Recorder(202, body={}, headers={"X-Message-Id": "sg-9"})
    provider = SendGridProvider("SG.SECRET", "Suryaa <alerts@example.com>", reply_to="Help <help@example.com>", client=client_for(rec))

    provider_id = provider.send(MESSAGE)

    request = rec.requests[0]
    assert str(request.url) == "https://api.sendgrid.com/v3/mail/send"
    assert request.headers["Authorization"] == "Bearer SG.SECRET"
    sent = rec.sent
    assert sent["personalizations"] == [{"to": [{"email": "meera@example.com"}]}]
    assert sent["from"] == {"email": "alerts@example.com", "name": "Suryaa"}
    assert sent["reply_to"] == {"email": "help@example.com"}
    assert [c["type"] for c in sent["content"]] == ["text/plain", "text/html"], "SendGrid rejects html before plain text"
    assert sent["headers"] == {"List-Unsubscribe": "<https://x.example/u>"}
    assert sent["categories"] == ["password_reset"] and sent["custom_args"] == {"message_id": "abc123"}
    assert provider_id == "sg-9"


def test_sendgrid_bare_sender_has_no_name_field():
    rec = Recorder(202, body={})
    SendGridProvider("k", "alerts@example.com", client=client_for(rec)).send(EmailMessage(to="x@example.com", subject="s", text="t"))
    assert rec.sent["from"] == {"email": "alerts@example.com"}
    assert [c["type"] for c in rec.sent["content"]] == ["text/plain"]


# -------------------------------------------------------------------------------------------------- error mapping


@pytest.mark.parametrize("provider_cls,ok_status", [(ResendProvider, 200), (SendGridProvider, 202)])
@pytest.mark.parametrize("status", [429, 500, 502, 503, 408])
def test_throttling_and_provider_outages_are_recoverable(provider_cls, ok_status, status):
    provider = provider_cls("k", "a@example.com", client=client_for(Recorder(status, body={"message": "later"})))
    with pytest.raises(RecoverableEmailError, match=str(status)):
        provider.send(MESSAGE)


@pytest.mark.parametrize("provider_cls", [ResendProvider, SendGridProvider])
@pytest.mark.parametrize("status", [400, 401, 403, 404, 422])
def test_a_rejected_message_is_permanent_and_never_retried(provider_cls, status):
    provider = provider_cls("k", "a@example.com", client=client_for(Recorder(status, body={"message": "sender not verified"})))
    with pytest.raises(PermanentEmailError, match="sender not verified"):
        provider.send(MESSAGE)


@pytest.mark.parametrize("provider_cls", [ResendProvider, SendGridProvider])
def test_a_network_failure_or_timeout_is_recoverable(provider_cls):
    def boom(request):
        raise httpx.ConnectTimeout("slow", request=request)

    with pytest.raises(RecoverableEmailError, match="ConnectTimeout"):
        provider_cls("k", "a@example.com", client=client_for(boom)).send(MESSAGE)


def test_the_api_key_never_appears_in_an_error():
    provider = ResendProvider("re_VERYSECRET", "a@example.com", client=client_for(Recorder(401, body={"message": "invalid api key"})))
    with pytest.raises(PermanentEmailError) as raised:
        provider.send(MESSAGE)
    assert "re_VERYSECRET" not in str(raised.value)


# ---------------------------------------------------------------------------------------------------- the console


def test_the_console_provider_logs_the_message_and_sends_nothing(caplog):
    with caplog.at_level(logging.WARNING, logger="volta.mail.console"):
        assert ConsoleProvider().send(MESSAGE) == "console"
    assert "plain body" in caplog.text and "m***@example.com" in caplog.text and "nothing was sent" in caplog.text
    assert "meera@example.com" not in caplog.text, "the recipient is masked"


# ---------------------------------------------------------------------------------------------- picking a provider


def test_no_key_means_email_is_off():
    assert resolved_provider_name(cfg()) == "" and not email_configured(cfg()) and build_provider(cfg()) is None


def test_a_key_alone_picks_its_provider_and_resend_wins_when_both_are_set():
    assert resolved_provider_name(cfg(RESEND_API_KEY="r")) == "resend"
    assert resolved_provider_name(cfg(SENDGRID_API_KEY="s")) == "sendgrid"
    assert resolved_provider_name(cfg(RESEND_API_KEY="r", SENDGRID_API_KEY="s")) == "resend"


def test_an_explicit_provider_without_its_key_is_off_and_never_falls_back_to_the_other_vendor():
    assert resolved_provider_name(cfg(EMAIL_PROVIDER="resend", SENDGRID_API_KEY="s")) == ""
    assert resolved_provider_name(cfg(EMAIL_PROVIDER="sendgrid", RESEND_API_KEY="r")) == ""
    assert resolved_provider_name(cfg(EMAIL_PROVIDER="SendGrid", SENDGRID_API_KEY="s")) == "sendgrid"
    assert resolved_provider_name(cfg(EMAIL_PROVIDER="mailgun", RESEND_API_KEY="r")) == "", "an unsupported name is off, not a guess"


def test_the_console_provider_is_development_only():
    assert resolved_provider_name(cfg(EMAIL_PROVIDER="console")) == "console"
    assert resolved_provider_name(cfg(EMAIL_PROVIDER="console", ENVIRONMENT="production")) == ""
    assert isinstance(build_provider(cfg(EMAIL_PROVIDER="console")), ConsoleProvider)


def test_built_providers_take_their_settings():
    resend = build_provider(cfg(RESEND_API_KEY=" r ", EMAIL_FROM="X <x@example.com>", EMAIL_REPLY_TO="r@example.com", EMAIL_TIMEOUT_SECONDS=3))
    assert isinstance(resend, ResendProvider) and resend._key == "r" and resend._sender == "X <x@example.com>"
    assert resend._reply_to == "r@example.com" and resend._timeout == 3
    assert isinstance(build_provider(cfg(SENDGRID_API_KEY="s")), SendGridProvider)


# ------------------------------------------------------------------------------------------------- message basics


def test_a_header_injection_attempt_is_refused():
    with pytest.raises(ValueError):
        EmailMessage(to="a@example.com", subject="Hi\r\nBcc: evil@example.com", text="t")
    with pytest.raises(ValueError):
        EmailMessage(to="a@example.com\nBcc: evil@example.com", subject="s", text="t")
    with pytest.raises(ValueError):
        EmailMessage(to="a@example.com", subject="s", text="t", headers={"X-A": "v\nBcc: evil"})


def test_address_helpers():
    assert split_address("Suryaa <alerts@example.com>") == ("Suryaa", "alerts@example.com")
    assert split_address('"Suryaa Energy" <alerts@example.com>') == ("Suryaa Energy", "alerts@example.com")
    assert split_address("alerts@example.com") == ("", "alerts@example.com")
    assert mask_address("meera@example.com") == "m***@example.com" and mask_address("nonsense") == "***"
