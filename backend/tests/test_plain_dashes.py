"""Generated text reaches the user with plain punctuation, never em or en dashes."""
import pytest

from app.core.text import plain_dashes
from app.modules.assistant.schemas import AssistantAnswer


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Yes — now is a good time; solar can cover it.", "Yes, now is a good time; solar can cover it."),
        ("Idle—not charging", "Idle, not charging"),
        ("Peak is 18:00–22:00 on weekdays", "Peak is 18:00 to 22:00 on weekdays"),
        ("Keep 5 – 50% in reserve", "Keep 5 to 50% in reserve"),
        ("— Battery is full —", "Battery is full"),
        ("Solar is strong —.", "Solar is strong."),
        ("No dashes here - just a hyphen.", "No dashes here - just a hyphen."),
        ("—", "—"),
    ],
)
def test_plain_dashes(raw: str, expected: str) -> None:
    assert plain_dashes(raw) == expected


def test_every_answer_field_is_cleaned() -> None:
    answer = AssistantAnswer(
        summary="Your battery is at 72% — enough for tonight.",
        observation="Solar 4.2 kW — load 1.1 kW.",
        explanation="Peak tariff runs 18:00–22:00.",
        recommendation="Run the washer now — it is free sunshine.",
        estimated_impact="About ₹18 saved — today.",
        data_time="2026-12-26T10:00:00+05:30",
    )
    text = " ".join([answer.summary, answer.observation, answer.explanation, answer.recommendation, answer.estimated_impact])
    assert "—" not in text and "–" not in text
    assert answer.explanation == "Peak tariff runs 18:00 to 22:00."
