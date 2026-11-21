"""Emailing the weekly and monthly report: who gets it, when, and what happens when it cannot be sent."""
import pytest

from app.agents_platform.ambient.narration import DeterministicNarrator
from app.agents_platform.ambient.reporter.notify import ReportEmailer
from app.agents_platform.ambient.reporter.render import render_html, render_text
from app.agents_platform.ambient.reporter.runner import ReporterRunner, RunResult
from app.agents_platform.ambient.reporter.service import ReportAlreadyExistsError, ReportService
from app.core.config import Settings
from app.modules.mail.mailer import CeleryMailer, DeferredMailer, drain_deferred
from app.modules.mail.templates import render
from app.modules.mail.unsubscribe import verify_unsubscribe
from tests.test_reporter_service_api import NOW, WEEK, config, gateway, make_user, reports, target
from tests.test_reporter_engine import hostile_body

ON = Settings(_env_file=None, EMAIL_PROVIDER="resend", RESEND_API_KEY="re_x")


class Outbox:
    def __init__(self):
        self.sent = []

    def send(self, template, to, **context):
        self.sent.append((template, to, context))
        return "queued"


def runner_with(gw, emailer):
    async def factory(db, t):
        return gw

    return ReporterRunner(energy=None, narrator=DeterministicNarrator(), settings=config(), clock=lambda: NOW, gateway_factory=factory, emailer=emailer)


def emailer_for(box, cfg=ON) -> ReportEmailer:
    return ReportEmailer(lambda db: box, cfg)


async def test_a_new_report_is_emailed_to_the_account_with_the_stored_page_and_a_working_unsubscribe(db_session):
    user, box = await make_user(db_session), Outbox()

    assert await runner_with(await gateway(), emailer_for(box)).run(db_session, target(user), WEEK) == RunResult("generated")

    [(template, to, ctx)] = box.sent
    (row,) = await reports(db_session)
    assert (template, to) == ("report", user.email)
    assert (ctx["kind"], ctx["label"]) == ("weekly", row.label if hasattr(row, "label") else ctx["label"])
    assert ctx["body_html"] == row.html and ctx["body_text"] == row.plain_text
    assert verify_unsubscribe(ctx["unsubscribe_url"].split("token=")[1]) == (user.id, "reports")
    assert ctx["app_url"].startswith("http")


async def test_running_the_same_period_again_does_not_email_it_again(db_session):
    user, box = await make_user(db_session), Outbox()
    runner = runner_with(await gateway(), emailer_for(box))
    await runner.run(db_session, target(user), WEEK)
    assert await runner.run(db_session, target(user), WEEK) == RunResult("skipped")
    assert len(box.sent) == 1


async def test_a_run_with_no_data_emails_nothing(db_session):
    user, box = await make_user(db_session), Outbox()
    assert await runner_with(await gateway(records=False), emailer_for(box)).run(db_session, target(user), WEEK) == RunResult("no_data")
    assert box.sent == []


async def test_losing_the_race_to_a_concurrent_run_emails_nothing(db_session, monkeypatch):
    async def lost(self, *a, **k):
        raise ReportAlreadyExistsError("2026-W46")

    monkeypatch.setattr(ReportService, "store", lost)
    user, box = await make_user(db_session), Outbox()
    assert await runner_with(await gateway(), emailer_for(box)).run(db_session, target(user), WEEK) == RunResult("skipped")
    assert box.sent == []


async def test_a_user_who_turned_report_emails_off_still_gets_the_report_but_not_the_email(db_session):
    user, box = await make_user(db_session), Outbox()
    user.email_reports_enabled = False
    await db_session.flush()

    assert await runner_with(await gateway(), emailer_for(box)).run(db_session, target(user), WEEK) == RunResult("generated")
    assert box.sent == [] and len(await reports(db_session)) == 1


async def test_a_deactivated_account_is_not_emailed(db_session):
    user, box = await make_user(db_session), Outbox()
    user.is_active = False
    await db_session.flush()
    await runner_with(await gateway(), emailer_for(box)).run(db_session, target(user), WEEK)
    assert box.sent == []


@pytest.mark.parametrize("cfg", [
    Settings(_env_file=None, EMAIL_PROVIDER="resend", RESEND_API_KEY="re_x", EMAIL_REPORTS_ENABLED=False),
    Settings(_env_file=None),
])
async def test_report_emails_are_off_when_switched_off_or_no_provider_is_configured(db_session, cfg):
    user, box = await make_user(db_session), Outbox()
    assert await runner_with(await gateway(), emailer_for(box, cfg)).run(db_session, target(user), WEEK) == RunResult("generated")
    assert box.sent == [] and len(await reports(db_session)) == 1


async def test_an_email_failure_never_undoes_or_fails_the_stored_report(db_session):
    class Broken:
        def send(self, *a, **k):
            raise RuntimeError("template bug")

    user = await make_user(db_session)
    assert await runner_with(await gateway(), emailer_for(Broken())).run(db_session, target(user), WEEK) == RunResult("generated")
    assert len(await reports(db_session)) == 1


async def test_without_an_emailer_nothing_changes(db_session):
    user = await make_user(db_session)
    assert await runner_with(await gateway(), None).run(db_session, target(user), WEEK) == RunResult("generated")


async def test_through_the_real_deferred_mailer_the_email_is_queued_only_after_the_commit(db_session, monkeypatch):
    queued = []
    monkeypatch.setattr(CeleryMailer, "send", lambda self, template, to, **ctx: queued.append((template, to)) or "queued")
    user = await make_user(db_session)

    await runner_with(await gateway(), ReportEmailer(DeferredMailer, ON)).run(db_session, target(user), WEEK)
    await drain_deferred()
    assert queued == [], "the report is not committed yet, so it is not emailed yet"

    await db_session.commit()
    await drain_deferred()
    assert queued == [("report", user.email)]


def test_a_hostile_report_stays_inert_inside_the_email():
    body = hostile_body()
    ctx = dict(label=body.label, kind=body.kind, body_html=render_html(body), body_text=render_text(body),
               unsubscribe_url="https://api.example.com/auth/email/unsubscribe?token=t0k3n0k3n0", app_url="https://app.example.com/")
    out = render("report", ctx)
    lowered = out.html.lower()
    assert "<script" not in lowered and "<img" not in lowered, "no markup from the report's text became a tag"
    assert "&lt;script&gt;" in lowered, "the hostile text is still there, as text"
    assert "Turn reports off" in out.html and out.headers["List-Unsubscribe"].startswith("<https://api.example.com/")
