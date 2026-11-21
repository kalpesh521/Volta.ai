"""The mail queue and worker: what is queued, retries and giving up, send-after-commit, log hygiene, metrics."""
import logging

import pytest

from app.core.config import Settings, settings
from app.core.metrics import EMAIL_DELIVERIES
from app.modules.mail import mailer as mailer_module
from app.modules.mail import tasks
from app.modules.mail.mailer import CeleryMailer, DeferredMailer, drain_deferred
from app.modules.mail.message import PermanentEmailError, RecoverableEmailError, TemplateError
from app.modules.mail.sender import deliver_email, deliver_templated

RESET = {"name": "Meera", "reset_url": "https://app.example.com/reset-password?token=SUPERSECRETTOKEN", "expires_minutes": "30"}


class FakeProvider:
    name = "fake"

    def __init__(self, error: Exception | None = None):
        self.sent = []
        self._error = error

    def send(self, message):
        if self._error is not None:
            raise self._error
        self.sent.append(message)
        return "fake-id"


def count(template: str, outcome: str) -> float:
    return EMAIL_DELIVERIES.labels(template=template, outcome=outcome)._value.get()


def on(monkeypatch) -> Settings:
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "resend")
    monkeypatch.setattr(settings, "RESEND_API_KEY", "re_x")
    return settings


class Queue:
    def __init__(self, fail: bool = False):
        self.calls, self._fail = [], fail

    def apply_async(self, args=None, **kwargs):
        if self._fail:
            raise ConnectionError("broker is down")
        self.calls.append(args)


# --------------------------------------------------------------------------------------------------- the queueing


def test_a_message_is_queued_with_its_template_context_and_a_unique_id(monkeypatch):
    on(monkeypatch)
    queue = Queue()
    monkeypatch.setattr(tasks.send_email, "apply_async", queue.apply_async)

    assert CeleryMailer().send("password_reset", "meera@example.com", **RESET) == "queued"
    assert CeleryMailer().send("password_reset", "meera@example.com", **RESET) == "queued"

    (template, to, context, first_id), (_, _, _, second_id) = queue.calls
    assert (template, to, context) == ("password_reset", "meera@example.com", RESET)
    assert first_id != second_id and len(first_id) == 32


def test_nothing_is_queued_when_email_is_off_or_the_address_is_unusable(monkeypatch):
    queue = Queue()
    monkeypatch.setattr(tasks.send_email, "apply_async", queue.apply_async)
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "")
    monkeypatch.setattr(settings, "RESEND_API_KEY", "")
    monkeypatch.setattr(settings, "SENDGRID_API_KEY", "")
    assert CeleryMailer().send("password_reset", "meera@example.com", **RESET) == "skipped"
    on(monkeypatch)
    assert CeleryMailer().send("password_reset", "", **RESET) == "skipped"
    assert CeleryMailer().send("password_reset", "not-an-address", **RESET) == "skipped"
    assert queue.calls == []


def test_a_broker_outage_is_a_status_not_an_exception(monkeypatch):
    on(monkeypatch)
    monkeypatch.setattr(tasks.send_email, "apply_async", Queue(fail=True).apply_async)
    before = count("password_reset", "failed")
    assert CeleryMailer().send("password_reset", "meera@example.com", **RESET) == "failed"
    assert count("password_reset", "failed") == before + 1


def test_a_bad_template_context_is_a_programming_error_raised_at_once(monkeypatch):
    on(monkeypatch)
    with pytest.raises(TemplateError):
        CeleryMailer().send("password_reset", "meera@example.com", name="Meera")
    with pytest.raises(TemplateError):
        CeleryMailer().send("no_such_template", "meera@example.com")


def test_the_worker_listens_on_the_notifications_queue():
    assert tasks.celery_app.conf.task_default_queue == "suryaa.notifications"
    assert tasks.celery_app.conf.task_acks_late is True
    assert tasks.send_email.name == "suryaa.send_email" and tasks.send_alert_email.name == "suryaa.send_alert_email"


# --------------------------------------------------------------------------------------------- after the commit


class Inner:
    def __init__(self):
        self.sent = []

    def send(self, template, to, **context):
        self.sent.append((template, to, context))
        return "queued"


async def test_a_deferred_email_is_queued_only_after_the_commit(db_session):
    inner = Inner()
    mailer = DeferredMailer(db_session, inner)

    assert mailer.send("password_reset", "meera@example.com", **RESET) == "deferred"
    await drain_deferred()
    assert inner.sent == [], "nothing goes out while the transaction is open"

    await db_session.commit()
    await drain_deferred()
    assert [(t, to) for t, to, _ in inner.sent] == [("password_reset", "meera@example.com")]


async def test_a_rolled_back_transaction_sends_nothing(db_session):
    from sqlalchemy import text

    await db_session.execute(text("select 1"))  # a request has touched the database, so a transaction is open
    inner = Inner()
    DeferredMailer(db_session, inner).send("password_reset", "meera@example.com", **RESET)

    await db_session.rollback()
    await db_session.commit()  # later work in the same session commits; the rolled-back email must not ride along
    await drain_deferred()

    assert inner.sent == []


async def test_a_session_that_ends_without_a_commit_sends_nothing(db_session):
    inner = Inner()
    DeferredMailer(db_session, inner).send("password_reset", "meera@example.com", **RESET)
    await drain_deferred()
    assert inner.sent == []


async def test_each_commit_sends_only_what_was_added_since_the_last(db_session):
    inner = Inner()
    mailer = DeferredMailer(db_session, inner)
    mailer.send("password_changed", "a@example.com", name="A")
    await db_session.commit()
    mailer.send("password_changed", "b@example.com", name="B")
    await db_session.commit()
    await db_session.commit()
    await drain_deferred()
    assert [to for _, to, _ in inner.sent] == ["a@example.com", "b@example.com"]


async def test_a_failure_while_queueing_after_the_commit_never_reaches_the_caller(db_session):
    class Broken:
        def send(self, template, to, **context):
            raise RuntimeError("boom")

    DeferredMailer(db_session, Broken()).send("password_changed", "a@example.com", name="A")
    await db_session.commit()  # must not raise
    await drain_deferred()


async def test_deferred_context_is_checked_immediately(db_session):
    with pytest.raises(TemplateError):
        DeferredMailer(db_session, Inner()).send("password_reset", "a@example.com", name="A")


# ------------------------------------------------------------------------------------------------ deliver_templated


def test_deliver_builds_the_message_from_the_template():
    provider = FakeProvider()
    assert deliver_templated("password_reset", "meera@example.com", RESET, "mid-1", provider=provider) == "sent"
    message = provider.sent[0]
    assert (message.to, message.category, message.message_id) == ("meera@example.com", "password_reset", "mid-1")
    assert "SUPERSECRETTOKEN" in message.text and "SUPERSECRETTOKEN" in message.html and message.subject


def test_deliver_is_skipped_without_a_provider(monkeypatch):
    for name in ("EMAIL_PROVIDER", "RESEND_API_KEY", "SENDGRID_API_KEY"):
        monkeypatch.setattr(settings, name, "")
    before = count("password_reset", "skipped")
    assert deliver_templated("password_reset", "meera@example.com", RESET) == "skipped"
    assert count("password_reset", "skipped") == before + 1


def test_the_log_never_holds_the_link_the_subject_or_the_full_address(caplog):
    with caplog.at_level(logging.DEBUG):
        deliver_templated("password_reset", "meera@example.com", RESET, provider=FakeProvider())
    assert "meera@example.com" not in caplog.text and "m***@example.com" in caplog.text
    assert "SUPERSECRETTOKEN" not in caplog.text and "Reset your" not in caplog.text


def test_the_first_versions_plain_alert_still_sends():
    provider = FakeProvider()
    assert deliver_email("meera@example.com", "Battery\nlow", "12%", provider=provider) == "sent"
    assert provider.sent[0].subject == "Battery low", "a subject is folded to one line"


# -------------------------------------------------------------------------------------------- retries in the task


class Retried(Exception):
    def __init__(self, exc, countdown):
        self.exc, self.countdown = exc, countdown


@pytest.fixture
def worker(monkeypatch):
    """The task body with Celery's retry replaced by something observable (no broker involved)."""

    def retry(exc=None, countdown=None, **_):
        raise Retried(exc, countdown)

    monkeypatch.setattr(tasks.send_email, "retry", retry)
    return tasks.send_email


def run_with(task, retries: int, outcome):
    task.push_request(retries=retries)
    try:
        return task.run("password_reset", "meera@example.com", RESET, "mid")
    finally:
        task.pop_request()


def raising(monkeypatch, error):
    def deliver(*args, **kwargs):
        raise error

    monkeypatch.setattr(tasks, "deliver_templated", deliver)


def test_a_successful_send_returns_sent(worker, monkeypatch):
    monkeypatch.setattr(tasks, "deliver_templated", lambda *a, **k: "sent")
    assert run_with(worker, 0, None) == "sent"


@pytest.mark.parametrize("attempt,expected_pause", [(0, 30), (1, 60), (2, 120)])
def test_a_recoverable_failure_retries_with_a_doubling_pause(worker, monkeypatch, attempt, expected_pause):
    error = RecoverableEmailError("503 busy")
    raising(monkeypatch, error)
    before = count("password_reset", "retried")

    with pytest.raises(Retried) as retried:
        run_with(worker, attempt, None)

    assert retried.value.countdown == expected_pause and retried.value.exc is error
    assert count("password_reset", "retried") == before + 1


def test_after_the_last_retry_the_task_gives_up_quietly(worker, monkeypatch, caplog):
    raising(monkeypatch, RecoverableEmailError("503 busy"))
    before = count("password_reset", "failed")
    with caplog.at_level(logging.ERROR, logger="volta.mail.worker"):
        assert run_with(worker, settings.EMAIL_MAX_RETRIES, None) == "failed"
    assert count("password_reset", "failed") == before + 1 and "gave up" in caplog.text


@pytest.mark.parametrize("error", [PermanentEmailError("403 sender not verified"), TemplateError("missing field")])
def test_a_rejection_or_a_bad_template_is_never_retried(worker, monkeypatch, error):
    raising(monkeypatch, error)
    before = count("password_reset", "failed")
    assert run_with(worker, 0, None) == "failed"
    assert count("password_reset", "failed") == before + 1


def test_an_unexpected_bug_is_not_swallowed(worker, monkeypatch):
    raising(monkeypatch, KeyError("bug"))
    with pytest.raises(KeyError):
        run_with(worker, 0, None)


def test_the_legacy_alert_task_retries_recoverable_errors_only(monkeypatch):
    monkeypatch.setattr(tasks, "deliver_email", lambda *a, **k: (_ for _ in ()).throw(PermanentEmailError("no")))
    assert tasks.send_alert_email.run("a@example.com", "s", "t") == "failed"

    def retry(exc=None, **_):
        raise Retried(exc, None)

    monkeypatch.setattr(tasks.send_alert_email, "retry", retry)
    monkeypatch.setattr(tasks, "deliver_email", lambda *a, **k: (_ for _ in ()).throw(RecoverableEmailError("busy")))
    with pytest.raises(Retried):
        tasks.send_alert_email.run("a@example.com", "s", "t")


def test_the_module_exposes_one_drain_helper():
    assert mailer_module.drain_deferred is drain_deferred
