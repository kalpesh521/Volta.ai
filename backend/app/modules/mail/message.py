"""The email message and the errors a provider can report."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

_ADDRESS = re.compile(r"[\w.+\-]+@[\w.\-]+\.[A-Za-z]{2,}")
_NAMED = re.compile(r"^\s*\"?([^\"<]*?)\"?\s*<([^<>]+)>\s*$")


class EmailError(Exception):
    """Base class: the message was not delivered."""


class RecoverableEmailError(EmailError):
    """A timeout, a network failure, a 429 or a 5xx from the provider: trying again later may work."""


class PermanentEmailError(EmailError):
    """The provider rejected the message (bad key, unverified sender, invalid address). Retrying cannot help."""


class TemplateError(EmailError):
    """An unknown template, or a context that lacks a field the template needs. A programming error, never retried."""


def split_address(raw: str) -> tuple[str, str]:
    """`"Suryaa <alerts@x.com>"` -> `("Suryaa", "alerts@x.com")`; a bare address has an empty name."""
    named = _NAMED.match(raw or "")
    if named:
        return named.group(1).strip(), named.group(2).strip()
    found = _ADDRESS.search(raw or "")
    return "", (found.group(0) if found else (raw or "").strip())


def mask_address(address: str) -> str:
    """`meera@example.com` -> `m***@example.com`: enough to correlate a log line, not enough to harvest."""
    local, _, domain = address.partition("@")
    return f"{local[:1]}***@{domain}" if domain else "***"


@dataclass(frozen=True)
class EmailMessage:
    """One message to one recipient. `text` is always present; `html` is the richer alternative."""

    to: str
    subject: str
    text: str
    html: str | None = None
    # Added to the message as headers (for example `List-Unsubscribe`). Names and values are validated by the provider.
    headers: dict[str, str] = field(default_factory=dict)
    # A short label for the provider's own reporting, such as `password_reset`.
    category: str = ""
    # Stable across retries of the same message; a provider that supports it will not send the same id twice.
    message_id: str = ""

    def __post_init__(self) -> None:
        for name, value in (("to", self.to), ("subject", self.subject)):
            if "\r" in value or "\n" in value:
                raise ValueError(f"{name} must be a single line (header injection)")
        for key, value in self.headers.items():
            if "\r" in key + value or "\n" in key + value:
                raise ValueError("header names and values must be single lines (header injection)")
