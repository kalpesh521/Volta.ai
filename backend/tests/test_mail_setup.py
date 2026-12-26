"""Email setup: the preflight check, the `python -m app.modules.mail` tool, compose, and the documented settings."""
from pathlib import Path

import pytest
import yaml

from app.agents_platform.preflight.checks import Status, check_email
from app.core.config import Settings, settings
from app.modules.mail import __main__ as cli
from app.modules.mail import tasks
from app.modules.mail.message import PermanentEmailError

ROOT = Path(__file__).resolve().parents[2]
SECRET = "re_SUPERSECRETVALUE123"


def cfg(**kw) -> Settings:
    base = dict(EMAIL_FROM="Suryaa <alerts@example.com>")
    base.update(kw)
    return Settings(_env_file=None, **base)


# ---------------------------------------------------------------------------------------------------- preflight


def test_email_off_is_a_warning_that_says_what_will_not_be_sent():
    check = check_email(cfg())
    assert check.status is Status.WARN and "password reset" in check.detail and "send-test" in check.fix


def test_a_provider_named_without_its_key_is_called_out():
    check = check_email(cfg(EMAIL_PROVIDER="sendgrid"))
    assert check.status is Status.WARN and "SENDGRID" not in check.detail.replace("EMAIL_PROVIDER=sendgrid but its API key is empty", "")
    assert "API key is empty" in check.detail


def test_a_configured_provider_passes_and_never_shows_the_key():
    check = check_email(cfg(EMAIL_PROVIDER="resend", RESEND_API_KEY=SECRET))
    assert check.status is Status.PASS and "resend" in check.detail and "alerts@example.com" in check.detail
    assert SECRET not in check.detail and "key set" in check.detail
    assert check_email(cfg(SENDGRID_API_KEY="SG.x")).status is Status.PASS


def test_the_placeholder_sender_is_flagged():
    check = check_email(Settings(_env_file=None, RESEND_API_KEY=SECRET))
    assert check.status is Status.WARN and "EMAIL_FROM" in check.detail


def test_console_is_fine_in_development_and_a_failure_in_production():
    assert check_email(cfg(EMAIL_PROVIDER="console")).status is Status.PASS
    prod = check_email(cfg(EMAIL_PROVIDER="console", ENVIRONMENT="production"))
    assert prod.status is Status.FAIL and "reset links" in prod.detail


def test_production_links_must_be_public_https_addresses():
    local = check_email(cfg(RESEND_API_KEY=SECRET, ENVIRONMENT="production"))
    assert local.status is Status.WARN and "FRONTEND_URL" in local.detail and "API_PUBLIC_URL" in local.detail
    good = cfg(RESEND_API_KEY=SECRET, ENVIRONMENT="production", FRONTEND_URL="https://app.example.com", API_PUBLIC_URL="https://api.example.com")
    assert check_email(good).status is Status.PASS


# ----------------------------------------------------------------------------------------------------------- CLI


@pytest.fixture
def isolated(monkeypatch):
    for name, value in (("EMAIL_PROVIDER", ""), ("RESEND_API_KEY", ""), ("SENDGRID_API_KEY", ""), ("EMAIL_FROM", "Suryaa <alerts@example.com>")):
        monkeypatch.setattr(settings, name, value)


def test_status_reports_off_with_a_failing_exit_code(isolated, capsys):
    assert cli.main(["status"]) == 1
    assert "none (email is off)" in capsys.readouterr().out


def test_status_shows_whether_a_key_is_set_but_never_the_key(isolated, monkeypatch, capsys):
    monkeypatch.setattr(settings, "RESEND_API_KEY", SECRET)
    assert cli.main(["status"]) == 0
    out = capsys.readouterr().out
    assert "provider in use : resend" in out and "RESEND_API_KEY  : set" in out and SECRET not in out


def test_send_test_refuses_when_email_is_off(isolated, capsys):
    assert cli.main(["send-test", "--to", "me@example.com"]) == 1
    assert "email is off" in capsys.readouterr().err


def test_send_test_sends_through_the_console_provider_without_the_queue(isolated, monkeypatch, caplog):
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "console")
    with caplog.at_level("WARNING", logger="volta.mail.console"):
        assert cli.main(["send-test", "--to", "me@example.com", "--template", "password_reset"]) == 0
    assert "m***@example.com" in caplog.text and "reset-password?token=[redacted]" in caplog.text
    assert "token=sample" not in caplog.text, "the console provider never logs a link token by default"


def test_send_test_reports_a_rejection_without_the_key(isolated, monkeypatch, capsys):
    monkeypatch.setattr(settings, "RESEND_API_KEY", SECRET)

    def rejected(*a, **k):
        raise PermanentEmailError("403 the sender domain is not verified")

    monkeypatch.setattr(cli, "deliver_templated", rejected)
    assert cli.main(["send-test", "--to", "me@example.com"]) == 1
    err = capsys.readouterr().err
    assert "NOT SENT" in err and "domain is not verified" in err and SECRET not in err


# --------------------------------------------------------------------------------------------------------- compose


def compose() -> dict:
    return yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))["services"]


def test_compose_runs_an_email_worker_on_the_queue_the_tasks_publish_to():
    worker = compose()["email-worker"]
    command = worker["command"]
    assert command[:2] == ["celery", "-A"] and command[2] == "app.modules.mail.tasks:celery_app"
    assert command[command.index("-Q") + 1] == tasks.celery_app.conf.task_default_queue == "suryaa.notifications"
    assert "threads" in command, "one process keeps the counters on one /metrics port"
    assert "rabbitmq" in worker["depends_on"]
    assert worker["environment"]["WORKER_METRICS_PORT"] == "9100"


def test_the_reporter_job_waits_for_the_broker_because_it_queues_report_emails():
    assert "rabbitmq" in compose()["reporter"]["depends_on"]


def test_the_celery_app_imports_with_its_task_names_stable():
    assert {tasks.send_email.name, tasks.send_alert_email.name} == {"suryaa.send_email", "suryaa.send_alert_email"}
    from app.modules.assistant.notifications import tasks as legacy

    assert legacy.celery_app is tasks.celery_app, "the old worker command still starts the same worker"


# -------------------------------------------------------------------------------------------- documented settings


EMAIL_SETTINGS = (
    "EMAIL_PROVIDER", "RESEND_API_KEY", "SENDGRID_API_KEY", "EMAIL_FROM", "EMAIL_REPLY_TO", "EMAIL_BRAND_NAME", "EMAIL_TIMEOUT_SECONDS",
    "EMAIL_MAX_RETRIES", "EMAIL_RETRY_BASE_SECONDS", "API_PUBLIC_URL", "PASSWORD_RESET_URL_PATH", "EMAIL_VERIFY_URL_PATH",
    "EMAIL_VERIFICATION_TOKEN_EXPIRE_HOURS", "EMAIL_SEND_WELCOME", "EMAIL_REPORTS_ENABLED", "RATE_LIMIT_EMAIL_VERIFICATION",
)


def test_the_env_example_documents_every_email_setting_and_agrees_with_its_default():
    text = (ROOT / "backend" / ".env.example").read_text(encoding="utf-8")
    fields = Settings.model_fields
    for name in EMAIL_SETTINGS:
        assert name in fields, f"{name} is not a setting any more"
        lines = [line for line in text.splitlines() if line.startswith(f"{name}=")]
        assert len(lines) == 1, f"{name} must appear once in .env.example"
        value = lines[0].split("=", 1)[1]
        default = fields[name].default
        if value == "":
            assert default == "", name
        elif isinstance(default, bool):
            assert (value.lower() == "true") == default, name
        else:
            assert type(default)(value) == default, name
    assert not any(line.startswith("RESEND_API_KEY=re_") or line.startswith("SENDGRID_API_KEY=SG.") for line in text.splitlines()), "no real key in the example"


def test_every_send_test_uses_a_fresh_idempotency_key(isolated, monkeypatch):
    """Resend remembers a key for 24 hours and rejects it when the message changed (a new sender, a new recipient)."""
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "console")
    keys = []
    monkeypatch.setattr(cli, "deliver_templated", lambda template, to, ctx, message_id="": keys.append(message_id) or "sent")
    assert cli.main(["send-test", "--to", "me@example.com"]) == 0
    assert cli.main(["send-test", "--to", "other@example.com"]) == 0
    assert len(keys) == 2 and keys[0] != keys[1] and all(len(k) == 32 for k in keys)
