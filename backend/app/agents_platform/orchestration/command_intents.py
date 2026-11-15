"""
Command intents: the two messages that ask the assistant to *write* something, detected by rules before routing.

    remember   "Remember that I run the washing machine after 11 am"        → the Memory agent saves one fact
    automation "Notify me when the battery drops below 20%"                 → the Automation Rule agent drafts a rule

They are a separate enum, beside `Intent` and `PlanningIntent`, for the same reason planning intents are: v1 shares
`Intent` and its eval set pins how every v1 question is routed. They are detected *first*, before the legacy rules, the
follow-up resolver and the router model, because

* the router model must never see them (nothing here needs a model to decide, and an untrusted message is never shown
  to one), and
* the legacy rules would otherwise read "whenever the battery drops below 20%, turn off the AC" as an order to switch
  the AC off *now*. As a command it is an automation to be drafted and approved, never an action.

Both intents are exclusive routes (see `planner.py`): each stores something, so neither runs beside another agent.
Detection is deliberately narrow. A miss falls back to the normal answer, which is harmless; a false positive would save a
fact or draft a rule the user did not ask for.
"""
from __future__ import annotations

import re
from enum import StrEnum

from app.agents_platform.memory_store.commands import extract_remember_command


class CommandIntent(StrEnum):
    REMEMBER = "remember"
    AUTOMATION_RULE = "automation_rule"


# Longer text is cut before matching, as `extract_remember_command` does: it keeps the patterns cheap on hostile input.
_SCAN_LIMIT = 1000

_FLAGS = re.IGNORECASE | re.UNICODE
_LEAD = r"^\s*(?:(?:hey|hi|hello|ok|okay)\s+)?(?:suryaa\s*[,:\-]?\s+)?(?:(?:please|pls|plz|kindly)\s+)?"
_POLITE = r"(?:(?:can|could|would|will)\s+you\s+(?:please\s+|pls\s+|kindly\s+)?)?"
_WHEN = r"(?:when|whenever|if|once|as\s+soon\s+as|every\s+time)"
_TELL = r"(?:notify|alert|warn|tell|message|ping|text|inform|remind)"
_ARTIFACT = r"(?:rule|automation|automations|alert|alerts|notification|notifications|trigger)"

def _compile(*patterns: str) -> tuple[re.Pattern[str], ...]:
    return tuple(re.compile(p, _FLAGS | re.DOTALL) for p in patterns)


# Phrasings that can only be a request to set something up, even when politely worded as a question.
_EXPLICIT: tuple[re.Pattern[str], ...] = _compile(
    # "create a rule", "set up an automation", "add a new alert"
    _LEAD + _POLITE + rf"(?:create|make|add|set\s*up|setup|build|write|new)\s+(?:me\s+)?(?:an?\s+|the\s+|one\s+)?(?:new\s+)?(?:\w+\s+)?{_ARTIFACT}\b",
    # "notify me when ...", "alert me if ...", "let me know when ...", "send me a notification when ..."
    _LEAD + _POLITE + rf"{_TELL}\s+(?:me|us)\b.{{0,40}}?\b{_WHEN}\b",
    _LEAD + _POLITE + rf"(?:let\s+(?:me|us)\s+know|give\s+(?:me|us)\s+an?\s+(?:alert|alarm|heads[\s-]?up))\b.{{0,40}}?\b{_WHEN}\b",
    _LEAD + _POLITE + rf"send\s+(?:me|us)\s+an?\s+(?:\w+\s+)?(?:notification|alert|message|push)\b.{{0,40}}?\b{_WHEN}\b",
)
# Phrasings that read as a standing instruction only when stated, not asked: "Whenever the grid is down my battery drains,
# why?" is a question about the past.
_STATED: tuple[re.Pattern[str], ...] = _compile(
    # "whenever the grid goes out, then ...", "every time the battery is below 20%, ..."
    _LEAD + r"(?:whenever|every\s+time)\b[^,;]{3,200}[,;]\s*(?:then\s+)?\S",
    # Hinglish: "jab battery 20% se kam ho to mujhe batana", "mujhe alert karna jab grid chala jaye"
    _LEAD + r"jab\b.{3,160}?\b(?:tab|toh|to)\s+(?:mujhe\s+|humein\s+|hume\s+)?(?:bata|batao|batana|alert|notify|message|sms)\w*",
    _LEAD + r"(?:mujhe|hume|humein)\s+(?:bata|batana|batao|alert|notify|message)\w*\s+(?:karna\s+)?jab\b",
)

# A message that only asks *about* rules is a question, not a request to write one.
_ABOUT_RULES = re.compile(
    rf"^\s*(?:what|which|how\s+do|how\s+does|how\s+can|how\s+many|do\s+i|does|is|are|can\s+i\s+see|show|list|why)\b.*\b{_ARTIFACT}\b",
    _FLAGS,
)


def is_automation_request(text: str) -> bool:
    if not isinstance(text, str):
        return False
    scanned = " ".join(text[:_SCAN_LIMIT].split())
    if not scanned or _ABOUT_RULES.match(scanned):
        return False
    if any(pattern.search(scanned) for pattern in _EXPLICIT):
        return True
    return not scanned.endswith("?") and any(pattern.search(scanned) for pattern in _STATED)


def detect_command(question: str) -> CommandIntent | None:
    """The command the message asks for, or None. "Remember" is checked first: it is anchored at the start of the message."""
    if extract_remember_command(question) is not None:
        return CommandIntent.REMEMBER
    if is_automation_request(question):
        return CommandIntent.AUTOMATION_RULE
    return None
