"""
The lifecycle of one MCP tool call: the single place that times it, traces it, counts it, logs it and audits it.

`McpTools` (tools.py) runs every tool through `ToolCallLifecycle.run`. Around the tool's own work it:

1. resolves the caller once (`principal()`, from the verified bearer token) and hands it to the tool;
2. opens one OpenTelemetry span, `mcp.tool {tool}` (a no-op span when tracing is off, see `app/core/telemetry.py`);
3. maps how the call ended to a `ToolOutcome`: the tool's own result outcome (ok, warned, blocked), a `ToolFailure`'s outcome
   and code (denied, rate_limited, tool_error), or `error` for anything unexpected, which is logged with its stack trace and
   replaced by a generic message so no SQL, stack or document text reaches the client;
4. records it: `MCP_TOOL_CALLS{tool, outcome}`, span attributes and status, one structured line on `volta.mcp.audit`, and one
   `mcp_tool_calls` row through the injected `ToolCallAuditWriter`.

The audit fails open: if the writer raises, the tool's result (or error) still goes to the client, the failure is logged and
`MCP_AUDIT_WRITE_FAILURES` goes up. A call with no caller (no valid token: the verifier normally refuses those before any
tool runs) has nobody to attribute a row to, so it is traced, counted and logged but not written.

Neither the arguments nor any token ever reach the span, the log line or the row; the row keeps a digest (see audit.py).
"""
from __future__ import annotations

import logging
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from opentelemetry import trace
from opentelemetry.trace import Span, Status, StatusCode

from app.core.metrics import MCP_AUDIT_WRITE_FAILURES, MCP_TOOL_CALLS
from app.core.telemetry import get_tracer
from app.mcp_server.audit import ToolCallAuditWriter, ToolCallRecord, ToolErrorCode, ToolOutcome
from app.mcp_server.contracts import Principal

__all__ = ["GENERIC_ERROR", "SPAN_PREFIX", "ToolCall", "ToolCallLifecycle", "ToolFailure", "ToolResult"]

logger = logging.getLogger("volta.mcp")
audit_logger = logging.getLogger("volta.mcp.audit")

GENERIC_ERROR = "Volta could not complete this request. Try again later."
SPAN_PREFIX = "mcp.tool"
_MS_PER_SECOND = 1000


class ToolFailure(Exception):
    """A refusal or failure to report to the MCP client. `str(exc)` is safe to show; `outcome` and `code` are recorded."""

    def __init__(self, message: str, *, code: ToolErrorCode, outcome: ToolOutcome = ToolOutcome.TOOL_ERROR) -> None:
        super().__init__(message)
        self.outcome = outcome
        self.code = code


@dataclass(frozen=True, slots=True)
class ToolResult:
    """What a tool returns to the lifecycle: the payload for the client and how the call ended."""

    payload: dict[str, Any]
    outcome: ToolOutcome = ToolOutcome.OK


ToolCall = Callable[[Principal | None], Awaitable[ToolResult]]


@dataclass(frozen=True, slots=True)
class _Ending:
    outcome: ToolOutcome
    error_code: str | None


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _client_name(principal: Principal) -> str:
    # `client_name` arrives with OAuth-registered clients; tokens minted in the app only carry the client id.
    return getattr(principal, "client_name", None) or principal.client_id


class ToolCallLifecycle:
    """Runs tool calls with timing, tracing, metrics, a structured log line and an audit row. Stateless across calls."""

    def __init__(
        self,
        *,
        writer: ToolCallAuditWriter,
        principal: Callable[[], Principal | None],
        tracer: trace.Tracer | None = None,
        monotonic: Callable[[], float] = time.perf_counter,
        utcnow: Callable[[], datetime] = _utcnow,
    ) -> None:
        self._writer = writer
        self._principal = principal
        self._tracer = tracer
        self._monotonic = monotonic
        self._utcnow = utcnow

    async def run(self, tool: str, arguments: Mapping[str, object], call: ToolCall) -> dict[str, Any]:
        """Run `call` for `tool`. Returns its payload or raises `ToolFailure`; everything else is recorded on the way out."""
        principal = self._principal()
        created_at = self._utcnow()
        started = self._monotonic()
        tracer = self._tracer or get_tracer()
        with tracer.start_as_current_span(
            f"{SPAN_PREFIX} {tool}", record_exception=False, set_status_on_exception=False
        ) as span:
            ending = _Ending(ToolOutcome.ERROR, ToolErrorCode.INTERNAL.value)
            try:
                result = await call(principal)
                ending = _Ending(result.outcome, None)
                return result.payload
            except ToolFailure as failure:
                ending = _Ending(failure.outcome, failure.code.value)
                raise
            except Exception:
                logger.exception("mcp tool failed tool=%s", tool)
                raise ToolFailure(GENERIC_ERROR, code=ToolErrorCode.INTERNAL, outcome=ToolOutcome.ERROR) from None
            finally:
                duration_ms = round((self._monotonic() - started) * _MS_PER_SECOND)
                await self._record(span, tool, arguments, principal, ending, created_at, duration_ms)

    async def _record(
        self,
        span: Span,
        tool: str,
        arguments: Mapping[str, object],
        principal: Principal | None,
        ending: _Ending,
        created_at: datetime,
        duration_ms: int,
    ) -> None:
        """Metric, span attributes, log line and audit row for one finished call."""
        MCP_TOOL_CALLS.labels(tool=tool, outcome=ending.outcome.value).inc()
        _annotate(span, tool, principal, ending, duration_ms)
        _log(tool, principal, ending, duration_ms)
        if principal is None:
            return  # nobody to attribute a row to (see the module docstring)
        await self._audit(
            ToolCallRecord.from_call(
                created_at=created_at,
                user_id=principal.user_id,
                household_id=principal.household_id,
                client_id=principal.client_id,
                client_name=_client_name(principal),
                token_id=principal.token_id,
                tool=tool,
                outcome=ending.outcome,
                error_code=ending.error_code,
                duration_ms=duration_ms,
                arguments=arguments,
            )
        )

    async def _audit(self, record: ToolCallRecord) -> None:
        """Write the row; on failure log and count, never raise (the audit fails open)."""
        try:
            await self._writer.write(record)
        except Exception:
            MCP_AUDIT_WRITE_FAILURES.inc()
            audit_logger.error(
                "mcp audit write failed tool=%s outcome=%s household=%s jti=%s",
                record.tool,
                record.outcome.value,
                record.household_id,
                record.token_id,
                exc_info=True,
            )


def _annotate(span: Span, tool: str, principal: Principal | None, ending: _Ending, duration_ms: int) -> None:
    if not span.is_recording():
        return  # tracing off: skip building attributes
    attributes: dict[str, str | int] = {
        "mcp.tool.name": tool,
        "mcp.outcome": ending.outcome.value,
        "mcp.duration_ms": duration_ms,
    }
    if principal is not None:
        attributes["mcp.client.id"] = principal.client_id
        attributes["volta.household_id"] = principal.household_id
    if ending.error_code is not None:
        attributes["mcp.error_code"] = ending.error_code
    span.set_attributes(attributes)
    if ending.outcome.is_failure:
        span.set_status(Status(StatusCode.ERROR, ending.error_code or ending.outcome.value))


def _log(tool: str, principal: Principal | None, ending: _Ending, duration_ms: int) -> None:
    level = logging.WARNING if ending.outcome is ToolOutcome.ERROR else logging.INFO
    audit_logger.log(
        level,
        "mcp tool call tool=%s outcome=%s error_code=%s duration_ms=%d client=%s user=%s household=%s jti=%s",
        tool,
        ending.outcome.value,
        ending.error_code or "-",
        duration_ms,
        principal.client_id if principal else "-",
        principal.user_id if principal else "-",
        principal.household_id if principal else "-",
        principal.token_id if principal else "-",
    )
