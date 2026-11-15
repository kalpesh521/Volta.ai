"""
The optional real-model call: ONE tiny request, behind the same call counter the eval harnesses use.

It exists to answer "does this key and model work at all?" and nothing else. It is refused unless the caller says
`--max-calls 1` (see `__main__`), it is checked against `ModelCallBudget` before anything is sent, retries and the fallback model
are switched off so one counted call is one request, and the answer is capped at 16 tokens. The result carries the model name,
the token counts and the latency; never the key.
"""
from __future__ import annotations

from collections.abc import Callable

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel

from app.agents_platform.evals.budget import ModelCallBudget
from app.agents_platform.preflight.checks import Check, Status
from app.ai.config import AISettings, LLMRole
from app.ai.llm.factory import ChatModelFactory
from app.ai.llm.gateway import LangChainStructuredLLM, StructuredLLM

PING_MAX_OUTPUT_TOKENS = 16


class Pong(BaseModel):
    ok: bool


def ping_settings(base: AISettings) -> AISettings:
    """One counted call is one request: no client retries, no fallback model, a tiny answer."""
    return base.model_copy(update={"AI_LLM_MAX_RETRIES": 0, "AI_FALLBACK_LLM_MODEL": "", "AI_LLM_MAX_OUTPUT_TOKENS": PING_MAX_OUTPUT_TOKENS})


def build_llm(settings: AISettings) -> StructuredLLM:
    """The real client. Building it sends nothing; the first request is the first `ainvoke`."""
    return LangChainStructuredLLM(ChatModelFactory(settings))


async def ping_model(
    ai: AISettings, budget: ModelCallBudget, *, build: Callable[[AISettings], StructuredLLM] = build_llm
) -> Check:
    title = "Real-model ping"
    settings = ping_settings(ai)
    target = settings.target(LLMRole.ANSWER)
    where = f"{target.provider}:{target.model}"
    llm = build(settings)
    if not llm.is_available(LLMRole.ANSWER):
        return Check("ping", title, Status.FAIL, f"{where}: the model client is not available (no key or provider package); nothing was sent", "fix the answer model checks above")
    if not budget.can_afford(1):
        return Check("ping", title, Status.FAIL, "the call budget does not allow a call; nothing was sent", "pass --max-calls 1")
    budget.charge(1)  # counted when sent: a failed request can still be billed
    try:
        result = await llm.ainvoke(
            LLMRole.ANSWER, Pong, [SystemMessage(content="Reply with ok set to true."), HumanMessage(content="ping")]
        )
    except Exception as exc:  # noqa: BLE001 - the report names the class of failure, never its message (it can quote a request)
        return Check("ping", title, Status.FAIL, f"{where}: the call failed ({type(exc).__name__}); 1 call was counted", "check the key, the model name and the provider's status")
    usage = result.usage
    return Check(
        "ping", title, Status.PASS,
        f"{where} answered in {result.latency_ms} ms using {usage.input_tokens} input and {usage.output_tokens} output tokens (1 call spent)",
    )
