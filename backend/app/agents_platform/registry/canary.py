"""
Canary assignment: which conversations run a candidate answer prompt version (tracker 5.4b).

    AI_CANARY_PROMPT_VERSION=2026-11-13.v6     the candidate (must be registered)
    AI_CANARY_FRACTION=0.05                    share of conversations that run it; 0 or an empty version = off

Assignment is a pure function of the conversation id, so it is stable (a conversation never changes arm between
questions, which would make its answers incomparable) and needs no storage. The hash is salted with the candidate's version,
so the conversations chosen for one experiment are not the same ones chosen for the next, and raising the fraction only ever
*adds* conversations to the canary (a conversation in at 5 % is still in at 10 %).

This module only decides the arm. It never touches the registry's default: promoting a version is an environment change
made by a person after reading `online/comparison.py`'s recommendation.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from enum import StrEnum


class Arm(StrEnum):
    CONTROL = "control"
    CANARY = "canary"


@dataclass(frozen=True)
class CanaryConfig:
    version: str = ""
    fraction: float = 0.0

    @property
    def enabled(self) -> bool:
        return bool(self.version) and self.fraction > 0.0


def bucket(conversation_id: str, salt: str) -> float:
    """A stable number in [0, 1) for this conversation under this experiment."""
    digest = hashlib.sha256(f"canary:{salt}:{conversation_id}".encode()).digest()
    return int.from_bytes(digest[:8], "big") / 2**64


def assign_arm(conversation_id: str, config: CanaryConfig) -> Arm | None:
    """`None` when no canary is running (so nothing is recorded as an experiment), else the conversation's arm."""
    if not config.enabled:
        return None
    return Arm.CANARY if bucket(conversation_id, config.version) < config.fraction else Arm.CONTROL
