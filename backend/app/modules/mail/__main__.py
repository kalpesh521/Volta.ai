"""
Check and try the email setup from a terminal.

    python -m app.modules.mail status
    python -m app.modules.mail send-test --to you@example.com [--template welcome]

`status` never prints a key, only whether one is set. `send-test` sends ONE real message through the configured provider, so
run it with your own address. It does not need the queue or the worker: it is the quickest way to learn that a key and a
verified sender work.
"""
from __future__ import annotations

import argparse
import sys
import uuid

from app.core.config import settings
from app.modules.mail.message import EmailError, split_address
from app.modules.mail.providers import resolved_provider_name
from app.modules.mail.sender import deliver_templated

_SAMPLE_CONTEXT: dict[str, dict[str, str]] = {
    "welcome": {"name": "Test User", "app_url": settings.FRONTEND_URL},
    "password_reset": {"name": "Test User", "reset_url": settings.FRONTEND_URL.rstrip("/") + "/reset-password?token=sample", "expires_minutes": "30"},
    "critical_alert": {"title": "Battery is low", "body": "Your battery is at 12%. This is a test message.", "app_url": settings.FRONTEND_URL},
}


def _state(value: str) -> str:
    return "set" if value.strip() else "not set"


def status() -> int:
    name = resolved_provider_name()
    _, sender = split_address(settings.EMAIL_FROM)
    print(f"provider in use : {name or 'none (email is off)'}")
    print(f"EMAIL_PROVIDER  : {settings.EMAIL_PROVIDER or '(empty: pick by key)'}")
    print(f"RESEND_API_KEY  : {_state(settings.RESEND_API_KEY)}")
    print(f"SENDGRID_API_KEY: {_state(settings.SENDGRID_API_KEY)}")
    print(f"sender          : {sender or '(none)'}")
    print(f"reply-to        : {settings.EMAIL_REPLY_TO or '(none)'}")
    print(f"frontend links  : {settings.FRONTEND_URL}")
    print(f"api links       : {settings.API_PUBLIC_URL}")
    problems = []
    if not name:
        problems.append("email is off: password reset, verification, alert and report emails will not be sent")
    if name == "console":
        problems.append("console provider: messages are written to the log (link tokens redacted), not sent")
    if sender.endswith("@localhost") or not sender:
        problems.append("EMAIL_FROM is still the placeholder: set an address on a domain verified with the provider")
    if settings.ENVIRONMENT.strip().lower() == "production":
        for label, url in (("FRONTEND_URL", settings.FRONTEND_URL), ("API_PUBLIC_URL", settings.API_PUBLIC_URL)):
            if "localhost" in url or not url.startswith("https://"):
                problems.append(f"{label} is {url}: links in real emails must be public https addresses")
    for problem in problems:
        print(f"WARNING: {problem}")
    return 1 if problems and name == "" else 0


def send_test(to: str, template: str) -> int:
    if template not in _SAMPLE_CONTEXT:
        print(f"template must be one of {sorted(_SAMPLE_CONTEXT)}", file=sys.stderr)
        return 2
    if not resolved_provider_name():
        print("email is off: set EMAIL_PROVIDER and its key first (run `status`)", file=sys.stderr)
        return 1
    try:
        outcome = deliver_templated(template, to, _SAMPLE_CONTEXT[template], uuid.uuid4().hex)  # a fresh key: Resend refuses a reused key with a changed message
    except EmailError as exc:
        print(f"NOT SENT: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(f"{outcome}: check the inbox of the address you gave (and its spam folder)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.modules.mail", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status", help="show the provider, sender and links in use")
    test = sub.add_parser("send-test", help="send one real message through the configured provider")
    test.add_argument("--to", required=True)
    test.add_argument("--template", default="welcome", choices=sorted(_SAMPLE_CONTEXT))
    args = parser.parse_args(argv)
    return status() if args.command == "status" else send_test(args.to, args.template)


if __name__ == "__main__":
    raise SystemExit(main())
