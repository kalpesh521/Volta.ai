"""
Prompt registry: every prompt version that can run, and which one is active.

Prompts are code, reviewed and tested like code, and a change to one changes what the assistant says. So a new
version is *added* beside the old one and switched on by configuration, never edited in place:

    AI_PROMPT_ANSWER_VERSION=2026-11-12.v5     switch on, per deployment, no code change
    AI_PROMPT_ANSWER_VERSION=                  back to the registry default: a rollback is an env change

The active version is recorded in every response (`meta.prompt_version`) and every trace, so an evaluation or an
incident can always be tied to the exact wording that produced it. An unknown version fails startup instead of
quietly falling back.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any

from langchain_core.messages import BaseMessage

from app.agents_platform.agents.automation_rule import prompt as rules_prompt
from app.agents_platform.registry.canary import Arm, CanaryConfig, assign_arm
from app.ai.config import AISettings
from app.core.metrics import PROMPT_ARM_REQUESTS
from app.modules.assistant import prompts

ANSWER = "answer"
ROUTER = "router"
RULES = "rules"  # the Automation Rule agent's drafting prompt

# name -> (versions in release order, default). The default is the version that has been measured.
_REGISTERED: dict[str, tuple[tuple[str, ...], str]] = {
    ANSWER: (
        (prompts.PROMPT_VERSION, prompts.PROMPT_VERSION_V5, prompts.PROMPT_VERSION_V6, prompts.PROMPT_VERSION_V7),
        # v7 (summary first, sections by answer format) is the default since 2026-12-08 by product decision, before a
        # real-model judge run. Roll back with AI_PROMPT_ANSWER_VERSION=2026-10-04.v4 (an env change, no deploy).
        prompts.PROMPT_VERSION_V7,
    ),
    ROUTER: ((prompts.PROMPT_VERSION,), prompts.PROMPT_VERSION),
    RULES: (rules_prompt.PROMPT_VERSIONS, rules_prompt.PROMPT_VERSION),
}


class UnknownPromptVersionError(ValueError):
    pass


def versions(name: str) -> tuple[str, ...]:
    return _REGISTERED[name][0]


def default_version(name: str) -> str:
    return _REGISTERED[name][1]


def resolve(name: str, requested: str = "") -> str:
    """The version to use: the requested one if registered, the default if none was requested."""
    chosen = requested.strip() or default_version(name)
    if chosen not in versions(name):
        raise UnknownPromptVersionError(
            f"prompt {name!r} has no version {chosen!r}; registered: {', '.join(versions(name))}"
        )
    return chosen


@dataclass(frozen=True)
class ResolvedPrompts:
    """
    The prompt versions one deployment runs. Built once at startup, so a bad setting fails fast.

    `answer_version` is the control. With a canary configured, `for_conversation` returns the copy a request should run:
    the candidate version for conversations in the canary, the control otherwise, with `arm` recording which. The field
    notes that depend on the facts (for example the saved-memory rule) are added by `prompts.answer_messages` for every
    version, so a canary arm gets them exactly as the control does.
    """

    answer_version: str = prompts.PROMPT_VERSION
    router_version: str = prompts.PROMPT_VERSION
    rules_version: str = rules_prompt.PROMPT_VERSION
    canary: CanaryConfig = CanaryConfig()
    arm: str | None = None  # None: no canary is running

    def for_conversation(self, conversation_id: str) -> ResolvedPrompts:
        arm = assign_arm(conversation_id, self.canary)
        if arm is None:
            return self
        chosen = replace(
            self, answer_version=self.canary.version if arm is Arm.CANARY else self.answer_version, arm=arm.value
        )
        PROMPT_ARM_REQUESTS.labels(arm=arm.value, prompt_version=chosen.answer_version).inc()
        return chosen

    def answer_messages(self, **kwargs: Any) -> list[BaseMessage]:
        return prompts.answer_messages(version=self.answer_version, **kwargs)

    def as_dict(self) -> dict[str, dict[str, Sequence[str] | str]]:
        return {
            ANSWER: {"active": self.answer_version, "registered": versions(ANSWER)},
            ROUTER: {"active": self.router_version, "registered": versions(ROUTER)},
            RULES: {"active": self.rules_version, "registered": versions(RULES)},
        }


def resolve_canary(settings: AISettings, control: str) -> CanaryConfig:
    """The canary this deployment runs, validated: an unknown version, or one equal to the control, stops startup."""
    version, fraction = settings.AI_CANARY_PROMPT_VERSION.strip(), settings.AI_CANARY_FRACTION
    if not version:
        if fraction > 0:
            raise ValueError("AI_CANARY_FRACTION is set but AI_CANARY_PROMPT_VERSION is empty: there is nothing to canary")
        return CanaryConfig()
    version = resolve(ANSWER, version)
    if version == control:
        raise ValueError(f"the canary prompt version {version!r} is the control version: nothing would be compared")
    return CanaryConfig(version=version, fraction=fraction)


def resolve_prompts(settings: AISettings) -> ResolvedPrompts:
    answer = resolve(ANSWER, settings.AI_PROMPT_ANSWER_VERSION)
    return ResolvedPrompts(
        answer_version=answer,
        router_version=resolve(ROUTER, settings.AI_PROMPT_ROUTER_VERSION),
        rules_version=resolve(RULES, settings.AI_PROMPT_RULES_VERSION),
        canary=resolve_canary(settings, answer),
    )
