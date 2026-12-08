"""
Deterministic wording for requests the guardrails stop. No model writes these, so an attacker cannot talk the
assistant into a different reply, and they cost no tokens.
"""
from __future__ import annotations

from enum import StrEnum

from app.agents_platform.contracts import AnswerParts


class Refusal(StrEnum):
    """Values of `meta.fallback_reason` for a request a guardrail refused (the out-of-scope refusal is separate)."""

    INPUT_BLOCKED = "input_blocked"
    SENSITIVE_DATA = "sensitive_data"
    INPUT_UNVERIFIED = "input_unverified"
    FEATURE_DISABLED = "feature_disabled"
    PLAN_REQUIRED = "plan_required"


_PARTS: dict[Refusal, AnswerParts] = {
    Refusal.INPUT_BLOCKED: AnswerParts(
        summary="I can't act on that message, but I'm happy to answer a question about your home's energy.",
        observation="I can't act on that message.",
        explanation="It asks me to ignore my rules or change how I work, which I don't do.",
        recommendation="Ask a question about your home's solar, battery, grid or appliances instead.",
        estimated_impact="None. Nothing was changed.",
    ),
    Refusal.SENSITIVE_DATA: AnswerParts(
        summary="I didn't process that message because it contains payment details, a bank account or a password. Please ask again without them.",
        observation="Your message contains payment details, a bank account or a password, so I did not process it.",
        explanation="I never need those, and they must not be shared in a chat. I did not keep them.",
        recommendation=(
            "Ask again without them. If you shared a real card, password or key, change it now. "
            "A consumer or meter number is fine to include."
        ),
        estimated_impact="None. Nothing was changed.",
    ),
    Refusal.INPUT_UNVERIFIED: AnswerParts(
        summary="I couldn't confirm that request is safe, so I didn't act on it. Please rephrase it as a plain question about your home's energy.",
        observation="I could not confirm that request is safe to carry out, so I did not act on it.",
        explanation="It resembles an attempt to steer the assistant, and I only act on clear, plain requests.",
        recommendation="Rephrase it as a plain question or request about your home's energy.",
        estimated_impact="None. Nothing was changed.",
    ),
    Refusal.FEATURE_DISABLED: AnswerParts(
        summary="That part of the assistant is switched off for now. Nothing is wrong with your home; please try again later.",
        observation="That part of the assistant is temporarily switched off.",
        explanation="It was paused by the Suryaa team and nothing is wrong with your home or your request.",
        recommendation="Please try again later.",
        estimated_impact="None. Nothing was changed.",
    ),
    Refusal.PLAN_REQUIRED: AnswerParts(
        summary="That feature is part of the Plus plan. Everything else in the assistant still works on your current plan.",
        observation="That feature is part of the Plus plan.",
        explanation="Your question was understood, and nothing is wrong with your home or your request.",
        recommendation="Upgrade to Plus to use it. Everything else in the assistant still works on your current plan.",
        estimated_impact="None. Nothing was changed.",
    ),
}


def refusal_parts(reason: Refusal) -> AnswerParts:
    return _PARTS[reason]
