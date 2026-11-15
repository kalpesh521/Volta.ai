"""
The `push` notification channel (tracker 4.4): the channel protocol and dispatcher, the signed webhook, and the promise that an
extra channel can never block or undo the in-app delivery. HTTP is a fake transport (httpx.MockTransport): no network.
"""
from __future__ import annotations

import asyncio
import dataclasses
import hashlib
import hmac
import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select

from app.ai.config import AISettings
from app.core.metrics import NOTIFICATION_DELIVERIES
from app.models.user import User
from app.modules.assistant.notifications import deliver
from app.modules.assistant.notifications.channels import (
    IN_APP,
    PUSH,
    ChannelDispatcher,
    DeliveryResult,
    OutboundNotification,
)
from app.modules.assistant.notifications.deliver import reset_channel_dispatcher, save_notification
from app.modules.assistant.notifications.models import HomeNotification
from app.modules.assistant.notifications.push import (
    ID_HEADER,
    SIGNATURE_HEADER,
    TIMESTAMP_HEADER,
    PushConfigError,
    WebhookPushChannel,
    build_push_channel,
    sign,
    validate_webhook_url,
)

URL = "https://push.example.com/hooks/volta"
SECRET = "s3cr3t-signing-key"
USER = uuid.UUID("11111111-1111-1111-1111-111111111111")


def message(**overrides) -> OutboundNotification:
    base = dict(
        id=str(uuid.uuid4()), kind="battery_low", priority="warning", title="Battery is low",
        body="Battery is at 15%, below your 20% alert.", created_at=datetime(2026, 11, 15, 10, 0, tzinfo=timezone.utc), recipient=str(USER),
    )
    base.update(overrides)
    return OutboundNotification(**base)


class Recorder:
    """A fake transport: answers from a script (a status code or an exception), and keeps every request."""

    def __init__(self, *answers) -> None:
        self.answers = list(answers) or [200]
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, tuple):
            return httpx.Response(answer[0], headers=answer[1])
        return httpx.Response(answer)

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self)


def channel(recorder: Recorder, **kw) -> tuple[WebhookPushChannel, list[float]]:
    pauses: list[float] = []

    async def sleep(seconds: float) -> None:
        pauses.append(seconds)

    ticks = iter(range(1_700_000_000, 1_700_000_100))
    chan = WebhookPushChannel(
        kw.pop("url", URL), kw.pop("secret", SECRET), transport=recorder.transport, clock=lambda: next(ticks), sleep=sleep, **kw
    )
    return chan, pauses


# ----------------------------------------------------------------------------------------------- the request


async def test_the_request_is_a_signed_json_post_to_the_configured_url():
    recorder = Recorder(200)
    chan, _ = channel(recorder)
    note = message()

    result = await chan.send(note)

    assert result.status == "sent" and result.channel == PUSH
    (request,) = recorder.requests
    assert request.method == "POST" and str(request.url) == URL and request.headers["content-type"] == "application/json"
    assert request.headers[ID_HEADER] == note.id
    timestamp = request.headers[TIMESTAMP_HEADER]
    expected = "sha256=" + hmac.new(SECRET.encode(), f"{timestamp}.".encode() + request.content, hashlib.sha256).hexdigest()
    assert request.headers[SIGNATURE_HEADER] == expected, "the receiver can verify it with nothing but the shared secret"
    assert request.headers[SIGNATURE_HEADER] == sign(SECRET, timestamp, request.content)


async def test_the_payload_is_exactly_what_the_in_app_list_shows_and_nothing_else():
    recorder = Recorder(200)
    chan, _ = channel(recorder)
    note = message()

    await chan.send(note)

    payload = json.loads(recorder.requests[0].content)
    assert set(payload) == {"id", "kind", "priority", "title", "body", "created_at", "recipient"}
    assert payload == {
        "id": note.id, "kind": "battery_low", "priority": "warning", "title": "Battery is low",
        "body": "Battery is at 15%, below your 20% alert.", "created_at": "2026-11-15T10:00:00+00:00", "recipient": str(USER),
    }
    assert SECRET not in recorder.requests[0].content.decode()


def test_the_outbound_message_has_seven_fields_and_none_of_them_is_personal_data():
    """Adding a field here is a privacy decision: this test is the place it has to be argued for."""
    assert [f.name for f in dataclasses.fields(OutboundNotification)] == ["id", "kind", "priority", "title", "body", "created_at", "recipient"]


async def test_a_message_built_from_a_saved_row_carries_no_email_name_or_home_id(db_session):
    user = User(email="private.person@example.com", name="Private Person", hashed_password=None)
    db_session.add(user)
    await db_session.flush()
    row = await save_notification(
        db_session, user_id=user.id, household_id="home_secret_123", kind="battery_low", title="Battery is low", body="Battery is at 15%.",
    )

    payload = OutboundNotification.from_row(row).to_payload()

    blob = json.dumps(payload)
    assert "private.person" not in blob and "Private Person" not in blob and "home_secret_123" not in blob
    assert payload["recipient"] == str(user.id) and payload["title"] == "Battery is low"


async def test_non_ascii_text_is_sent_as_utf8_and_signed_over_those_bytes():
    recorder = Recorder(200)
    chan, _ = channel(recorder)

    await chan.send(message(title="बैटरी कम है", body="बैटरी 15% है"))

    request = recorder.requests[0]
    assert json.loads(request.content)["title"] == "बैटरी कम है"
    assert request.headers[SIGNATURE_HEADER] == sign(SECRET, request.headers[TIMESTAMP_HEADER], request.content)


# ---------------------------------------------------------------------------------- retries, timeouts, redirects


async def test_a_server_error_is_retried_with_a_growing_pause_and_the_same_id():
    recorder = Recorder(503, 502, 200)
    chan, pauses = channel(recorder, max_attempts=3, backoff_seconds=0.5)
    note = message()

    result = await chan.send(note)

    assert result.status == "sent" and len(recorder.requests) == 3 and pauses == [0.5, 1.0]
    assert {r.headers[ID_HEADER] for r in recorder.requests} == {note.id}, "the receiver can de-duplicate a retry"
    stamps = [int(r.headers[TIMESTAMP_HEADER]) for r in recorder.requests]
    assert stamps == sorted(set(stamps)), "each attempt is signed with its own, later timestamp"


@pytest.mark.parametrize("status", [429, 408, 500, 503])
async def test_retryable_statuses_are_retried_up_to_the_limit_and_then_reported_as_failed(status):
    recorder = Recorder(status)
    chan, pauses = channel(recorder, max_attempts=3)

    result = await chan.send(message())

    assert result.status == "failed" and len(recorder.requests) == 3 and len(pauses) == 2, "bounded: three tries, two pauses"


@pytest.mark.parametrize("status", [400, 401, 403, 404, 410, 422])
async def test_a_client_error_is_final_and_not_retried(status):
    recorder = Recorder(status)
    chan, pauses = channel(recorder, max_attempts=5)

    result = await chan.send(message())

    assert result.status == "failed" and len(recorder.requests) == 1 and pauses == []


@pytest.mark.parametrize("error", [httpx.ConnectTimeout("slow"), httpx.ReadTimeout("slow"), httpx.ConnectError("refused")])
async def test_timeouts_and_connection_errors_are_retried_then_reported_not_raised(error):
    recorder = Recorder(error)
    chan, _ = channel(recorder, max_attempts=3)

    result = await chan.send(message())

    assert result.status == "failed" and len(recorder.requests) == 3 and type(error).__name__ in result.detail


async def test_a_redirect_is_never_followed():
    recorder = Recorder((302, {"Location": "http://169.254.169.254/latest/meta-data/"}))
    chan, _ = channel(recorder)

    result = await chan.send(message())

    assert result.status == "failed" and len(recorder.requests) == 1, "the second request, to the metadata address, was never made"
    assert all("169.254" not in str(r.url) for r in recorder.requests)


async def test_the_timeout_is_set_on_the_client():
    seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.extensions["timeout"])
        return httpx.Response(200)

    chan = WebhookPushChannel(URL, SECRET, timeout_seconds=1.5, transport=httpx.MockTransport(handler))
    await chan.send(message())
    assert seen == [{"connect": 1.5, "read": 1.5, "write": 1.5, "pool": 1.5}]


# ------------------------------------------------------------------------------------------ the destination


@pytest.mark.parametrize(
    "url",
    [
        "http://push.example.com/hook",  # not https
        "ftp://push.example.com/hook",
        "//push.example.com/hook",
        "https:///hook",  # no host
        "https://user:pass@push.example.com/hook",  # credentials
        "https://localhost/hook",
        "https://LOCALHOST:8443/hook",
        "https://app.localhost/hook",
        "https://127.0.0.1/hook",
        "https://10.0.0.5/hook",
        "https://172.16.4.4/hook",
        "https://192.168.1.10/hook",
        "https://169.254.169.254/latest/meta-data/",  # the cloud metadata address
        "https://0.0.0.0/hook",
        "https://[::1]/hook",
        "https://[fe80::1]/hook",
        "",
        "not a url",
    ],
)
def test_only_an_https_url_to_a_public_host_is_accepted(url):
    with pytest.raises(PushConfigError):
        validate_webhook_url(url)
    with pytest.raises(PushConfigError):
        WebhookPushChannel(url, SECRET)


@pytest.mark.parametrize("url", ["https://push.example.com/hook", "https://hooks.example.org:8443/a/b?c=d", "https://8.8.8.8/hook"])
def test_a_public_https_destination_is_accepted(url):
    assert validate_webhook_url(url) == url


def test_a_webhook_without_a_secret_is_refused_never_sent_unsigned():
    for secret in ("", "   "):
        with pytest.raises(PushConfigError):
            WebhookPushChannel(URL, secret)


def settings(**kw) -> AISettings:
    return AISettings(_env_file=None, **kw)


def test_push_is_off_unless_the_url_is_configured():
    assert build_push_channel(settings()) is None
    assert build_push_channel(settings(AI_PUSH_WEBHOOK_URL="  ")) is None


def test_push_is_on_with_a_url_and_a_secret_and_off_with_a_bad_configuration(caplog):
    assert isinstance(build_push_channel(settings(AI_PUSH_WEBHOOK_URL=URL, AI_PUSH_WEBHOOK_SECRET=SECRET)), WebhookPushChannel)
    with caplog.at_level("ERROR", logger="volta.notifications.push"):
        assert build_push_channel(settings(AI_PUSH_WEBHOOK_URL=URL)) is None, "a URL without a secret leaves push off"
        assert build_push_channel(settings(AI_PUSH_WEBHOOK_URL="http://push.example.com", AI_PUSH_WEBHOOK_SECRET=SECRET)) is None
    assert caplog.text.count("push notifications are OFF") == 2 and SECRET not in caplog.text


def test_the_secret_never_appears_in_the_settings_repr():
    assert SECRET not in repr(settings(AI_PUSH_WEBHOOK_URL=URL, AI_PUSH_WEBHOOK_SECRET=SECRET))


def test_nothing_a_user_controls_can_name_the_webhook_url():
    """The URL is read from configuration in exactly one place; no function that takes a request, a rule or text builds one."""
    root = Path(__file__).resolve().parents[1] / "app"
    users = sorted(str(p.relative_to(root)) for p in root.rglob("*.py") if "AI_PUSH_WEBHOOK_URL" in p.read_text())
    allowed = {"ai/config.py", "modules/assistant/notifications/push.py", "agents_platform/preflight/checks.py"}  # the last only reports on it
    assert {"ai/config.py", "modules/assistant/notifications/push.py"} <= set(users) <= allowed, users
    from app.modules.assistant.notifications import channels

    assert not re.search(r"\burl\b", Path(channels.__file__).read_text().split('"""', 2)[2]), "the dispatcher takes no URL at all"


# ------------------------------------------------------------------------------------------ the dispatcher


class FakeChannel:
    def __init__(self, name=PUSH, *, fail: Exception | None = None, result: str = "sent") -> None:
        self.name, self.fail, self.result, self.sent = name, fail, result, []
        self.release = asyncio.Event()
        self.hold = False

    async def send(self, msg: OutboundNotification) -> DeliveryResult:
        self.sent.append(msg)
        if self.hold:
            await self.release.wait()
        if self.fail is not None:
            raise self.fail
        return DeliveryResult(self.name, self.result)  # type: ignore[arg-type]


def counter(outcome: str, channel: str = PUSH) -> float:
    return NOTIFICATION_DELIVERIES.labels(channel=channel, outcome=outcome)._value.get()


async def test_a_channel_that_raises_is_contained_and_counted():
    failing = FakeChannel(fail=RuntimeError("provider exploded with the title 'Battery is low' in its message"))
    before = counter("failed")

    results = await ChannelDispatcher({PUSH: failing}).send(message(), [IN_APP, PUSH])

    assert [(r.channel, r.status) for r in results] == [(PUSH, "failed")] and results[0].detail == "RuntimeError"
    assert counter("failed") == before + 1


async def test_a_failure_in_one_channel_does_not_stop_the_next():
    first, second = FakeChannel("a", fail=RuntimeError("x")), FakeChannel("b")
    results = await ChannelDispatcher({"a": first, "b": second}).send(message(), ["a", "b"])
    assert [r.status for r in results] == ["failed", "sent"] and len(second.sent) == 1


async def test_scheduling_returns_at_once_even_if_the_channel_hangs():
    slow = FakeChannel()
    slow.hold = True
    dispatcher = ChannelDispatcher({PUSH: slow})

    started = asyncio.get_running_loop().time()
    dispatcher.schedule(message(), [IN_APP, PUSH])
    assert asyncio.get_running_loop().time() - started < 0.05, "the caller is not made to wait"
    await asyncio.sleep(0)
    assert dispatcher.in_flight == 1 and len(slow.sent) == 1

    slow.release.set()
    await dispatcher.drain(2)
    assert dispatcher.in_flight == 0


async def test_scheduling_never_raises_when_a_channel_fails():
    dispatcher = ChannelDispatcher({PUSH: FakeChannel(fail=ValueError("x"))})
    dispatcher.schedule(message(), [PUSH])  # must not raise
    await dispatcher.drain(2)
    assert dispatcher.in_flight == 0


async def test_the_number_of_sends_in_flight_is_bounded_and_the_overflow_is_dropped_not_queued():
    slow = FakeChannel()
    slow.hold = True
    dispatcher = ChannelDispatcher({PUSH: slow}, max_in_flight=2)
    before = counter("dropped")

    for _ in range(5):
        dispatcher.schedule(message(), [PUSH])
    await asyncio.sleep(0)

    assert dispatcher.in_flight == 2 and len(slow.sent) == 2 and counter("dropped") == before + 3
    slow.release.set()
    await dispatcher.drain(2)


async def test_a_channel_nobody_configured_is_skipped_quietly():
    before = counter("skipped")
    dispatcher = ChannelDispatcher({})
    dispatcher.schedule(message(), [IN_APP, PUSH])
    assert dispatcher.in_flight == 0 and counter("skipped") == before + 1
    assert await dispatcher.send(message(), [PUSH]) == []


async def test_the_in_app_name_alone_schedules_nothing():
    chan = FakeChannel()
    dispatcher = ChannelDispatcher({PUSH: chan})
    dispatcher.schedule(message(), [IN_APP])
    await dispatcher.drain(1)
    assert chan.sent == []


# ------------------------------------------------------------- save_notification: in-app first, push after commit


@pytest.fixture
def fake_push(monkeypatch):
    chan = FakeChannel()
    monkeypatch.setattr(deliver, "channel_dispatcher", lambda: ChannelDispatcher({PUSH: chan}))
    return chan


async def a_user(db) -> User:
    user = User(email=f"{uuid.uuid4().hex}@example.com", name="T", hashed_password=None)
    db.add(user)
    await db.flush()
    return user


async def note(db, user, **kw):
    return await save_notification(
        db, user_id=user.id, household_id="home_001", kind="battery_low", title="Battery is low", body="Battery is at 15%.", dedupe="none", **kw
    )


async def test_a_push_is_sent_only_after_the_commit_and_the_in_app_row_exists_either_way(db_session, fake_push):
    user = await a_user(db_session)
    row = await note(db_session, user, channels=(IN_APP, PUSH))

    assert row is not None and (await db_session.get(HomeNotification, row.id)) is not None, "the in-app row is there at once"
    await asyncio.sleep(0)
    assert fake_push.sent == [], "nothing is pushed while the transaction can still roll back"

    await db_session.commit()
    await asyncio.sleep(0)
    assert [m.id for m in fake_push.sent] == [str(row.id)] and fake_push.sent[0].recipient == str(user.id)


async def test_a_rolled_back_notification_is_never_pushed(db_session, fake_push):
    user = await a_user(db_session)
    await note(db_session, user, channels=(IN_APP, PUSH))

    await db_session.rollback()
    await asyncio.sleep(0)

    assert fake_push.sent == []
    await db_session.commit()
    await asyncio.sleep(0)
    assert fake_push.sent == [], "and the discarded one is not sent by a later commit either"


async def test_a_commit_that_fails_never_produces_a_push(db_session, fake_push):
    from sqlalchemy.exc import IntegrityError

    user = await a_user(db_session)
    await note(db_session, user, channels=(IN_APP, PUSH))
    db_session.add(User(email=user.email, name="duplicate", hashed_password=None))  # violates the unique email when the commit flushes

    with pytest.raises(IntegrityError):
        await db_session.commit()
    await asyncio.sleep(0)

    assert fake_push.sent == [], "the push goes out after a commit that happened, not before one that may fail"


async def test_a_failing_push_never_blocks_or_removes_the_in_app_notification(db_session, monkeypatch):
    failing = FakeChannel(fail=RuntimeError("provider down"))
    dispatcher = ChannelDispatcher({PUSH: failing})
    monkeypatch.setattr(deliver, "channel_dispatcher", lambda: dispatcher)
    published: list[dict] = []

    async def publish(household_id, event):
        published.append(event)

    monkeypatch.setattr(deliver, "publish", publish)
    user = await a_user(db_session)

    row = await note(db_session, user, channels=(IN_APP, PUSH))
    await db_session.commit()
    await dispatcher.drain(2)

    assert len(failing.sent) == 1, "the push was tried and failed"
    assert row is not None and len(published) == 1, "the in-app delivery (the feed) happened regardless"
    assert (await db_session.execute(select(HomeNotification).where(HomeNotification.id == row.id))).scalar_one().title == "Battery is low"


async def test_a_hanging_push_does_not_delay_the_caller(db_session, monkeypatch):
    slow = FakeChannel()
    slow.hold = True
    dispatcher = ChannelDispatcher({PUSH: slow})
    monkeypatch.setattr(deliver, "channel_dispatcher", lambda: dispatcher)
    user = await a_user(db_session)

    row = await asyncio.wait_for(note(db_session, user, channels=(IN_APP, PUSH)), timeout=2)
    await asyncio.wait_for(db_session.commit(), timeout=2)

    assert row is not None
    slow.release.set()
    await dispatcher.drain(2)


async def test_with_only_in_app_requested_nothing_is_queued_for_any_other_channel(db_session, fake_push):
    user = await a_user(db_session)
    await note(db_session, user)
    await note(db_session, user, channels=(IN_APP,))
    await db_session.commit()
    await asyncio.sleep(0)
    assert fake_push.sent == []


async def test_push_requested_but_not_configured_still_delivers_in_app(db_session, monkeypatch):
    monkeypatch.setattr(deliver, "channel_dispatcher", lambda: ChannelDispatcher({}))
    user = await a_user(db_session)
    before = counter("skipped")

    row = await note(db_session, user, channels=(IN_APP, PUSH))
    await db_session.commit()

    assert row is not None and counter("skipped") == before + 1


async def test_the_dispatcher_the_app_builds_follows_the_settings(monkeypatch):
    reset_channel_dispatcher()
    monkeypatch.setattr(deliver, "get_ai_settings", lambda: settings())
    assert deliver.channel_dispatcher().configured(PUSH) is False
    reset_channel_dispatcher()
    monkeypatch.setattr(deliver, "get_ai_settings", lambda: settings(AI_PUSH_WEBHOOK_URL=URL, AI_PUSH_WEBHOOK_SECRET=SECRET))
    assert deliver.channel_dispatcher().configured(PUSH) is True
    reset_channel_dispatcher()


# ------------------------------------------------------------------- the automation rule's `push` channel


async def test_a_rule_notifying_on_push_sends_a_push_and_a_rule_on_app_does_not(db_session, fake_push):
    from app.agents_platform.automation import make_reading
    from tests.test_automation_service import HOME, T0, active, executor, low_battery, make_user

    user = await make_user(db_session)
    push_rule = low_battery("push-rule")
    push_rule["actions"][0]["channel"] = "push"
    await active(db_session, user, push_rule)
    await executor().process(db_session, HOME, make_reading(T0, soc_percent=10.0), T0)
    await db_session.commit()
    await asyncio.sleep(0)
    assert len(fake_push.sent) == 1 and fake_push.sent[0].kind == "low_battery" and fake_push.sent[0].recipient == str(user.id)

    other = await make_user(db_session)
    await active(db_session, other, low_battery("app-rule"), home="home_002")
    await executor().process(db_session, "home_002", make_reading(T0, soc_percent=10.0), T0)
    await db_session.commit()
    await asyncio.sleep(0)
    assert len(fake_push.sent) == 1, "a rule on the app channel stays in the app"


async def test_the_default_transport_is_never_used_in_these_tests():
    """A guard on the guard: the webhook channel only ever talks through the transport it was given here."""
    recorder = Recorder(200)
    chan, _ = channel(recorder)
    await chan.send(message())
    assert len(recorder.requests) == 1
