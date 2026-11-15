"""What the model returns: one boolean and one JSON document. Nothing here is ever shown to the user."""
from __future__ import annotations

from pydantic import BaseModel, Field


class RuleDraft(BaseModel):
    supported: bool = Field(
        description=(
            "False when the request needs a metric, device, notification, action or timing that is not in the "
            "vocabulary given in the system message. Never substitute a different metric for the one asked."
        )
    )
    rule_json: str = Field(
        default="",
        description="The rule as ONE JSON object (as text) in the automation rule format. Empty when supported is false.",
    )
