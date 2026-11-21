"""Alert and rule emails: the `email` channel, the critical-alert path after the commit, and `email` in the rule language."""
import asyncio
import typing
import uuid
from contextlib import asynccontextmanager

import pytest

from app.agents_platform.automation import describe, dsl, executor as executor_module
from app.agents_platform.automation.dsl import NotifyAction
from app.core.config import settings
from app.models.user import User
from app.modules.assistant.notifications import deliver
from app.modules.assistant.notifications.channels import (
    EMAIL, IN_APP, KNOWN_CHANNELS, ChannelDispatcher, OutboundNotification,
)
from app.modules.assistant.notifications.deliver import reset_channel_dispatcher, save_notification
from app.modules.assistant.notifications.email_channel import EmailNotificationChannel
from app.modules.mail.mailer import CeleryMailer


class Recorder:
    def __init__(self, status="queued"):
        self.sent, self._status = [], status

    def send(self, template, to, **context):
        self.sent.append((template, to, context))
        return self._status


def message(priority="info", recipient=None, **kw) -> OutboundNotification:
    from datetime import datetime, timezone

    base = dict(id="n1", kind="automation_triggered", priority=priority, title="Automation ran", body="Your automation just triggered.",
                created_at=datetime.now(timezone.utc), recipient=recipient or str(uuid.uuid4()))
    base.update(kw)
    return OutboundNotification(**base)


async def a_user(db, *, active=True) -> User:
    user = User(email=f"{uuid.uuid4().hex}@example.com", name="T", hashed_password=None, is_active=active)
    db.add(user)
    await db.flush()
    return user


def channel_for(db, recorder) -> EmailNotificationChannel:
    @asynccontextmanager
    async def factory():
        yield db

    return EmailNotificationChannel(recorder, factory)


@pytest.fixture
def email_on(monkeypatch):
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "resend")
    monkeypatch.setattr(settings, "RESEND_API_KEY", "re_x")


# ------------------------------------------------------------------------------------------------------- the channel


async def test_a_notification_is_emailed_to_the_account_address(db_session):
    user, rec = await a_user(db_session), Recorder()
    result = await channel_for(db_session, rec).send(message(recipient=str(user.id)))

    assert (result.channel, result.status) == (EMAIL, "sent")
    [(template, to, ctx)] = rec.sent
    assert (template, to) == ("notification", user.email)
    assert (ctx["title"], ctx["body"]) == ("Automation ran", "Your automation just triggered.") and ctx["app_url"].startswith("http")


async def test_a_critical_notification_is_left_to_the_alert_path_so_nobody_gets_two_emails(db_session):
    user, rec = await a_user(db_session), Recorder()
    result = await channel_for(db_session, rec).send(message("critical", recipient=str(user.id)))
    assert result.status == "skipped" and rec.sent == []


@pytest.mark.parametrize("recipient", ["not-a-uuid", str(uuid.uuid4())])
async def test_an_unknown_recipient_is_skipped(db_session, recipient):
    rec = Recorder()
    assert (await channel_for(db_session, rec).send(message(recipient=recipient))).status == "skipped" and rec.sent == []


async def test_a_deactivated_account_is_not_emailed(db_session):
    user, rec = await a_user(db_session, active=False), Recorder()
    assert (await channel_for(db_session, rec).send(message(recipient=str(user.id)))).status == "skipped" and rec.sent == []


@pytest.mark.parametrize("status,expected", [("failed", "failed"), ("skipped", "skipped")])
async def test_the_queue_outcome_is_reported_honestly(db_session, status, expected):
    user = await a_user(db_session)
    assert (await channel_for(db_session, Recorder(status)).send(message(recipient=str(user.id)))).status == expected


async def test_a_mailer_that_raises_is_contained_by_the_dispatcher_and_never_reaches_the_caller(db_session):
    class Boom:
        def send(self, *a, **k):
            raise RuntimeError("broker exploded")

    user = await a_user(db_session)
    [result] = await ChannelDispatcher({EMAIL: channel_for(db_session, Boom())}).send(message(recipient=str(user.id)), (IN_APP, EMAIL))
    assert result.status == "failed"


def test_the_address_is_not_part_of_what_a_channel_receives():
    assert "email" not in message().to_payload() and set(message().to_payload()) == {"id", "kind", "priority", "title", "body", "created_at", "recipient"}


def test_email_is_a_known_channel():
    assert EMAIL in KNOWN_CHANNELS


# ----------------------------------------------------------------------------------------- the app's dispatcher


async def test_the_dispatcher_the_app_builds_has_email_only_when_a_provider_is_configured(monkeypatch):
    for name in ("EMAIL_PROVIDER", "RESEND_API_KEY", "SENDGRID_API_KEY"):
        monkeypatch.setattr(settings, name, "")
    reset_channel_dispatcher()
    assert deliver.channel_dispatcher().configured(EMAIL) is False
    monkeypatch.setattr(settings, "SENDGRID_API_KEY", "SG.x")
    reset_channel_dispatcher()
    assert deliver.channel_dispatcher().configured(EMAIL) is True
    reset_channel_dispatcher()


# -------------------------------------------------------------------------------- after the commit, not before


@pytest.fixture
def fake_email(monkeypatch, db_session):
    rec = Recorder()
    monkeypatch.setattr(deliver, "channel_dispatcher", lambda: ChannelDispatcher({EMAIL: channel_for(db_session, rec)}))
    return rec


async def note(db, user, kind="automation_triggered", **kw):
    return await save_notification(db, user_id=user.id, household_id="home_001", kind=kind, title="Automation ran", body="It ran.", dedupe="none", **kw)


async def test_a_rule_email_goes_out_only_after_the_commit(db_session, fake_email):
    user = await a_user(db_session)
    row = await note(db_session, user, channels=(IN_APP, EMAIL))
    assert row is not None
    await asyncio.sleep(0.05)
    assert fake_email.sent == [], "nothing is emailed while the transaction can still roll back"

    await db_session.commit()
    await asyncio.sleep(0.1)
    assert [(t, to) for t, to, _ in fake_email.sent] == [("notification", user.email)]


async def test_a_rolled_back_notification_is_never_emailed(db_session, fake_email):
    user = await a_user(db_session)
    await note(db_session, user, channels=(IN_APP, EMAIL))
    await db_session.rollback()
    await db_session.commit()
    await asyncio.sleep(0.1)
    assert fake_email.sent == []


async def test_without_the_email_channel_requested_nothing_is_emailed(db_session, fake_email):
    user = await a_user(db_session)
    await note(db_session, user, channels=(IN_APP,))
    await db_session.commit()
    await asyncio.sleep(0.1)
    assert fake_email.sent == []


# ------------------------------------------------------------------------------- critical alerts, after the commit


@pytest.fixture
def queued(monkeypatch):
    sent = []
    monkeypatch.setattr(CeleryMailer, "send", lambda self, template, to, **ctx: sent.append((template, to, ctx)) or "queued")
    return sent


async def test_a_critical_alert_is_emailed_after_the_commit_and_marked_queued(db_session, email_on, queued):
    from app.modules.mail.mailer import drain_deferred

    user = await a_user(db_session)
    row = await save_notification(db_session, user_id=user.id, household_id="home_001", kind="low_battery", title="Battery is low", body="At 12%.", dedupe="none")
    assert row.priority == "critical" and row.email_status == "queued"
    await drain_deferred()
    assert queued == [], "not before the commit"

    await db_session.commit()
    await drain_deferred()
    [(template, to, ctx)] = queued
    assert (template, to, ctx["title"], ctx["body"]) == ("critical_alert", user.email, "Battery is low", "At 12%.")


async def test_a_rolled_back_critical_alert_is_never_emailed(db_session, email_on, queued):
    from sqlalchemy import text
    from app.modules.mail.mailer import drain_deferred

    user = await a_user(db_session)
    await db_session.execute(text("select 1"))
    await save_notification(db_session, user_id=user.id, household_id="home_001", kind="grid_outage", title="Grid outage", body="Down.", dedupe="none")
    await db_session.rollback()
    await db_session.commit()
    await drain_deferred()
    assert queued == []


async def test_a_critical_alert_without_email_configured_is_skipped_not_queued(db_session, monkeypatch, queued):
    for name in ("EMAIL_PROVIDER", "RESEND_API_KEY", "SENDGRID_API_KEY"):
        monkeypatch.setattr(settings, name, "")
    user = await a_user(db_session)
    row = await save_notification(db_session, user_id=user.id, household_id="home_001", kind="inverter_fault", title="Inverter fault", body="E1.", dedupe="none")
    await db_session.commit()
    assert row.email_status == "skipped" and queued == []


async def test_warning_and_info_alerts_are_never_emailed_by_the_alert_path(db_session, email_on, queued):
    from app.modules.mail.mailer import drain_deferred

    user = await a_user(db_session)
    for kind in ("high_grid_import", "grid_restored", "recommendation_ready"):
        row = await save_notification(db_session, user_id=user.id, household_id="home_001", kind=kind, title="t", body="b", dedupe="none")
        assert row.email_status == "skipped"
    await db_session.commit()
    await drain_deferred()
    assert queued == []


# --------------------------------------------------------------------------------------- the rule language


def test_the_rule_language_accepts_email_and_rejects_other_channels():
    base = {"kind": "notify", "template": "rule_triggered", "params": {}}
    assert NotifyAction.model_validate({**base, "channel": "email"}).channel == "email"
    for bad in ("sms", "whatsapp", "EMAIL", ""):
        with pytest.raises(Exception):
            NotifyAction.model_validate({**base, "channel": bad})


def test_every_channel_the_language_allows_has_a_delivery_mapping():
    allowed = set(typing.get_args(dsl.NotifyAction.model_fields["channel"].annotation))
    assert allowed == set(executor_module._CHANNELS_FOR), "a channel added to the language must be mapped to deliveries"
    assert executor_module._CHANNELS_FOR["email"] == ("in_app", "email")
    assert all(IN_APP in channels for channels in executor_module._CHANNELS_FOR.values()), "the in-app copy always exists"


def test_a_rule_that_emails_says_so_when_it_is_described_to_the_user():
    action = NotifyAction.model_validate({"kind": "notify", "channel": "email", "template": "rule_triggered", "params": {}})
    assert "email" in describe.describe_action(action, {})
    plain = NotifyAction.model_validate({"kind": "notify", "channel": "app", "template": "rule_triggered", "params": {}})
    assert "email" not in describe.describe_action(plain, {})


async def test_a_rule_with_the_email_channel_emails_and_a_rule_on_the_app_channel_does_not(db_session, fake_email):
    from app.agents_platform.automation import make_reading
    from tests.test_automation_service import HOME, T0, active, executor, low_battery, make_user

    user = await make_user(db_session)
    rule = low_battery("email-rule")
    rule["actions"] = [{"kind": "notify", "channel": "email", "template": "rule_triggered", "params": {}}]
    await active(db_session, user, rule)
    await executor().process(db_session, HOME, make_reading(T0, soc_percent=10.0), T0)
    await db_session.commit()
    await asyncio.sleep(0.1)
    assert [(t, to) for t, to, _ in fake_email.sent] == [("notification", user.email)]

    other = await make_user(db_session)
    quiet = low_battery("app-rule")
    quiet["actions"] = [{"kind": "notify", "channel": "app", "template": "rule_triggered", "params": {}}]
    await active(db_session, other, quiet, home="home_002")
    await executor().process(db_session, "home_002", make_reading(T0, soc_percent=10.0), T0)
    await db_session.commit()
    await asyncio.sleep(0.1)
    assert len(fake_email.sent) == 1, "a rule on the app channel stays in the app"
