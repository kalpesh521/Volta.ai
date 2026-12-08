"""
"Which device first?": the optimiser's placed appliances as a ranked list.

The order is the order the solver placed them in time (earliest window first; at the same time the bigger load first,
because it needs the most spare solar). Every number comes from the solver's own facts: the rank adds no arithmetic.
`needs_spare_solar_kw` is the device's rated kW, the spare solar it needs to run without grid import, so the answer can
state the threshold honestly instead of claiming "no grid import" from a small surplus.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from app.agents_platform.contracts import AnswerParts


def _when(start: str) -> tuple[bool, str]:
    """Sort key for a slot label: today's "HH:MM" before "HH:MM tomorrow"."""
    return start.endswith("tomorrow"), start


def priority_order(facts: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The placed, non-critical appliances in the order to run them, each with its window and the spare solar it needs."""
    placed = [
        a
        for a in facts.get("appliances") or []
        if isinstance(a, Mapping) and a.get("placed") and a.get("start") and not a.get("critical")
    ]
    placed.sort(key=lambda a: (*_when(str(a["start"])), -float(a.get("rated_kw") or 0)))
    return [
        {
            "rank": rank,
            "name": a.get("name", "appliance"),
            "rated_kw": a.get("rated_kw"),
            "window": f"{a['start']}-{a.get('end', '')}".rstrip("-"),
            "needs_spare_solar_kw": a.get("rated_kw"),
        }
        for rank, a in enumerate(placed, start=1)
    ]


def priority_draft(order: list[dict[str, Any]]) -> AnswerParts | None:
    """Plain wording for the ranked list, used when the model is off. None when nothing could be placed."""
    if not order:
        return None
    first = order[0]
    lines = [f"{item['rank']}. {str(item['name']).capitalize()}: {item['rated_kw']} kW, {item['window']}" for item in order]
    return AnswerParts(
        summary=(
            f"I'd start with the {first['name']} ({first['rated_kw']} kW) at {first['window']}, "
            + ("then the others in this order." if len(order) > 1 else "when solar is strong enough.")
        ),
        recommendation="\n".join(lines),
        explanation=(
            "Each one runs without grid import only when spare solar is at least its own kW, so they are spread "
            "across the hours your solar forecast can carry them."
        ),
        estimated_impact="",
    )
