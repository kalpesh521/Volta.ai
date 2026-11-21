"""Compatibility names for the alert email code. The implementation lives in `app.modules.mail` (docs/multi-agent/22-email.md)."""
from app.modules.mail.message import PermanentEmailError, RecoverableEmailError  # noqa: F401
from app.modules.mail.providers import email_configured, resolved_provider_name
from app.modules.mail.sender import deliver_email  # noqa: F401


def resolved_provider() -> str:
    return resolved_provider_name()


__all__ = ["PermanentEmailError", "RecoverableEmailError", "deliver_email", "email_configured", "resolved_provider"]
