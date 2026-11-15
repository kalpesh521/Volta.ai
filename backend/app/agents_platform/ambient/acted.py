"""
The one fact other parts of the platform may tell the Recommender: "this user just did something".

A `Recommendation` becomes `acted` only through a signal built here from something the **user** did and the platform
recorded: they confirmed a device action (`DEVICE_CONFIRMED`) or approved an automation rule (`RULE_APPROVED`). A model
never produces one. This module has no dependencies, so the device-action and automation packages can emit signals
without importing the Recommender. The matching rules live in `recommender/acting.py`.
"""
from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class ActedOrigin(StrEnum):
    DEVICE_CONFIRMED = "device_confirmed"  # the user confirmed a device action and it was queued
    RULE_APPROVED = "rule_approved"  # the user approved an automation rule that proposes this action


@dataclass(frozen=True)
class ActedSignal:
    user_id: uuid.UUID
    household_id: str
    device: str  # the device key, for example "washing_machine"
    command: str  # on | schedule | set_level | off | turn_on ... as the source calls it; matching normalises it
    at: datetime  # timezone-aware
    origin: ActedOrigin


# What an emitter is given: an async callable that never raises (see `RecommendationService.on_user_acted`).
ActedSink = Callable[[ActedSignal], Awaitable[int]]
