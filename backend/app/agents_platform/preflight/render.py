"""The checklist as text or JSON."""
from __future__ import annotations

import json
from collections.abc import Sequence

from app.agents_platform.preflight.checks import Check, Status, exit_code, summary

_MARK = {Status.PASS: "PASS", Status.WARN: "WARN", Status.FAIL: "FAIL"}


def render_text(checks: Sequence[Check], *, calls_spent: int = 0) -> str:
    lines = ["Real-model preflight", ""]
    width = max((len(c.title) for c in checks), default=0)
    for c in checks:
        lines.append(f"[{_MARK[c.status]}] {c.title.ljust(width)}  {c.detail}")
        if c.status is not Status.PASS and c.fix:
            lines.append(f"       -> {c.fix}")
    counts = summary(checks)
    lines += ["", f"{counts['PASS']} pass, {counts['WARN']} warn, {counts['FAIL']} fail.   Model calls made: {calls_spent}."]
    lines.append("Result: NOT READY (fix the FAIL lines)" if exit_code(checks) else "Result: ready (read the WARN lines)")
    return "\n".join(lines)


def render_json(checks: Sequence[Check], *, calls_spent: int = 0) -> str:
    return json.dumps(
        {
            "ready": exit_code(checks) == 0,
            "summary": summary(checks),
            "model_calls": calls_spent,
            "checks": [{"id": c.id, "title": c.title, "status": c.status.value, "detail": c.detail, "fix": c.fix} for c in checks],
        },
        indent=2,
    )
