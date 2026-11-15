"""
The user-facing answer of the Automation Rule agent. Deterministic: built from engine output (the stored automation, its
dry-run summary, the validator's problem *codes*) and fixed sentences. No model writes any of it.

Validator messages are not repeated to the user: they quote what the model wrote. Codes are mapped to fixed sentences
here instead, so a manipulated draft cannot put its own words into the reply.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from app.agents_platform.agents.automation_rule.prompt import usable_metrics
from app.agents_platform.agents.automation_rule.repair import DraftOutcome
from app.agents_platform.automation.schemas import AutomationOut
from app.agents_platform.automation.templates import TEMPLATES
from app.agents_platform.automation.validation import ValidationContext
from app.agents_platform.contracts import AnswerParts

APPROVE_PATH = "/v2/assistant/automations"
CHECK_CODE_CHARS = 12

# What each problem code means to a homeowner. A code not listed gets the generic sentence.
_PROBLEM_SENTENCES: Mapping[str, str] = {
    "unknown_metric": "it needs a measurement I cannot watch",
    "metric_unavailable": "it needs data your home does not have, such as a battery or a tariff price",
    "unknown_device": "it names a device your home does not have",
    "critical_device_turn_off": "it would switch off a critical device, which no automation may do",
    "device_not_controllable": "it controls a device that cannot be controlled remotely",
    "threshold_out_of_range": "a threshold is outside what that measurement can be",
    "bool_metric_condition": "an on/off measurement was compared like a number",
    "cooldown_too_short": "it could repeat too often",
    "repetition_unbounded": "it could repeat too often",
    "condition_never_true": "its condition can never be true, so it would never fire",
    "condition_always_true": "its condition is always true, so it would fire constantly",
    "condition_branch_never_true": "part of its condition can never be true",
    "template_metric_mismatch": "its notification does not match what the rule watches",
    "name_invalid": "its name was not plain text",
}
_GENERIC_PROBLEM = "it did not pass the safety checks"


def _problem_sentences(codes: Iterable[str], limit: int = 3) -> list[str]:
    sentences = dict.fromkeys(_PROBLEM_SENTENCES.get(code, _GENERIC_PROBLEM) for code in codes)
    return list(sentences)[:limit]


def supported_summary(ctx: ValidationContext, names: Mapping[str, str]) -> str:
    """What a rule can watch and do in this home, in words, from the same registries the validator uses."""
    watched = [str(m["description"]).lower() for m in usable_metrics(ctx) if "<device_key>" not in str(m["id"])]
    devices = [names.get(d.key, d.key) for d in ctx.devices.values()]
    notices = sorted({t.title.lower() for t in TEMPLATES.values()})
    parts = [f"A rule can watch: {', '.join(watched)}."]
    if devices:
        parts.append(f"It can also watch the power of: {', '.join(devices)}.")
    parts.append(f"It can send these notifications: {', '.join(notices)}.")
    return " ".join(parts)


def unsupported(outcome: DraftOutcome, ctx: ValidationContext, names: Mapping[str, str]) -> AnswerParts:
    why = _problem_sentences(outcome.problem_codes)
    explanation = (
        f"I could not write that as a rule because {' and '.join(why)}." if why else
        "I could not write that as a rule: it needs something outside what automations can watch or do."
    )
    return AnswerParts(
        observation="I did not create an automation for that, because I will not guess at something I cannot watch.",
        explanation=f"{explanation} {supported_summary(ctx, names)}",
        recommendation='Try one of those, for example "Notify me when the battery is below 20%".',
        estimated_impact="None. Nothing was saved.",
    )


def exhausted(outcome: DraftOutcome) -> AnswerParts:
    why = _problem_sentences(outcome.problem_codes)
    detail = f" The problem: {' and '.join(why)}." if why else ""
    return AnswerParts(
        observation="I could not turn that into an automation that passes the safety checks, so I did not create one.",
        explanation=f"I tried {outcome.attempts} time{'s' if outcome.attempts != 1 else ''} to write it.{detail}",
        recommendation="Say it more simply, with one condition and one notification, for example \"Alert me if grid import goes above 3 kW\".",
        estimated_impact="None. Nothing was saved.",
    )


def model_off() -> AnswerParts:
    return AnswerParts(
        observation="I cannot draft automations right now.",
        explanation="Writing a rule needs the assistant's language model, which is switched off or unavailable for this request.",
        recommendation="Try again later. You can also create an automation yourself on the automations page.",
        estimated_impact="None. Nothing was saved.",
    )


def model_failed() -> AnswerParts:
    return AnswerParts(
        observation="I could not draft that automation just now.",
        explanation="The language model did not answer. Nothing was saved.",
        recommendation="Please try again in a moment.",
        estimated_impact="None. Nothing was saved.",
    )


def at_limit(message: str) -> AnswerParts:
    """`message` is the automation service's own limit text (it holds numbers only, never user text)."""
    return AnswerParts(
        observation="I did not create a new automation.",
        explanation=message,
        recommendation="Open the automations page, approve, reject or delete one, then ask again.",
        estimated_impact="None. Nothing was saved.",
    )


def dry_run_sentences(report: Mapping[str, Any]) -> tuple[str, list[str]]:
    """(the sentence for the answer, warnings) from the dry run's summary. Counts come straight from the engine."""
    used = int(report.get("readings_used") or 0)
    if used == 0:
        return (
            "There was no recent history to replay, so I cannot say how often it would trigger.",
            ["No history was available to test this automation against."],
        )
    fired = int(report.get("fired_count") or 0)
    days = float(report.get("history_days") or 0)
    span = f"your last {used} readings (about {days:g} day{'s' if days != 1 else ''})"
    if fired == 0:
        return f"Replayed against {span}, it would not have triggered.", []
    worst = int(report.get("per_day_max") or 0)
    text = f"Replayed against {span}, it would have triggered {fired} time{'s' if fired != 1 else ''}"
    text += f", at most {worst} in one day." if worst else "."
    warnings: list[str] = []
    if report.get("noisy"):
        limit = report.get("noisy_threshold_per_day")
        text += f" That is more than {limit} a day, so it may be noisy; a stricter threshold or a longer hold time would help."
        warnings.append("This automation would have triggered often in your recent history.")
    if days < 1:
        warnings.append("The history used was shorter than a day, so this is a rough guide.")
    return text, warnings


def proposed(out: AutomationOut) -> tuple[AnswerParts, list[str]]:
    """The answer for a rule that was validated, dry-run and stored as pending approval."""
    dry, warnings = dry_run_sentences(out.dry_run)
    check = out.fingerprint[:CHECK_CODE_CHARS]
    return (
        AnswerParts(
            observation=f"I drafted the automation \"{out.name}\". {out.summary}",
            explanation=dry,
            recommendation=(
                f"It is waiting for your approval and does nothing until you give it. Review it on the automations page and "
                f"approve it there, or call POST {APPROVE_PATH}/{out.id}/approve with the fingerprint shown on the automation "
                f"(it starts with {check}). Reject it if it is not what you meant."
            ),
            estimated_impact="None yet. No device command was created and nothing is switched on.",
        ),
        warnings,
    )
