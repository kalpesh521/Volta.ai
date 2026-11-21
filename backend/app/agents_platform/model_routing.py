"""
Where the supervisor meets model routing (doc 20): the facts the policy needs, taken from this platform's own types.

`app.ai.llm.routing` is the policy and knows nothing about agents, plans or budgets; this module turns an `Admission`
into `RequestFacts` and an answer's agent results into a `RouteHint`, builds the process router from settings, and
picks the model port one request runs with. Three call sites use it: `build_platform` (the router), the service's
`_build` (the request's model port) and the `synthesize` node (the answer's hint).
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from app.agents_platform.budgets.service import BudgetStatus
from app.agents_platform.budgets.tiers import Tier
from app.agents_platform.contracts import AgentName, AgentResult
from app.agents_platform.online.pricing import parse_price_table
from app.ai.config import AISettings
from app.ai.llm.gated import GatedLLM
from app.ai.llm.gateway import StructuredLLM
from app.ai.llm.routed import ModelRouter
from app.ai.llm.routing import RequestFacts, RouteHint

if TYPE_CHECKING:  # admission imports the platform, which imports this module
    from app.agents_platform.api.admission import Admission

# Agents whose numbers come from solvers and scenarios: their answers explain a plan, which is where a stronger model
# earns its cost (doc 18: the planning answers are the longest prompts and the most frequent grounding retries).
PLANNING_AGENTS = frozenset({AgentName.FORECAST, AgentName.OPTIMIZER, AgentName.BILL_TARIFF})


def answer_hint(results: Sequence[AgentResult], attempts: int) -> RouteHint:
    """
    The answer call's complexity: how many agents' facts it merges, whether any is a planning agent, and whether this
    is a regeneration (`attempts` answers were already written this turn, and the gate rejected the last one).
    """
    return RouteHint(
        agents=len(results),
        planning=any(r.agent in PLANNING_AGENTS for r in results),
        regeneration=attempts > 0,
    )


def budget_fraction(status: BudgetStatus | None) -> float | None:
    """
    The smaller of the daily and monthly shares left, from what admission saw (this request's own hold not counted).
    None when budgets are off, the store could not be read, or a limit is 0: routing never guesses a budget.
    """
    if status is None or not status.known or status.limit <= 0:
        return None
    shares = [status.remaining / status.limit]
    if status.monthly_limit > 0:
        shares.append(status.monthly_remaining / status.monthly_limit)
    return min(shares)


def request_facts(admission: Admission) -> RequestFacts:
    return RequestFacts(plan=admission.tier.value, budget_fraction=budget_fraction(admission.budget))


def request_llm(base: StructuredLLM, admission: Admission, router: ModelRouter | None) -> StructuredLLM:
    """
    The model port one request runs with. Off for this request (kill switch, spent budget) wins over everything; with no
    router (AI_ROUTING_TIERS empty) it is `base` itself, so behaviour is exactly what it was before routing.
    """
    if not admission.llm_allowed:
        return GatedLLM(base, reason=admission.degraded_reason or "disabled")
    if router is None:
        return base
    return router.for_request(base, request_facts(admission))


def build_router(settings: AISettings) -> ModelRouter | None:
    """The process router, or None when routing is off. Bad tier JSON, plan or provider raises: startup stops."""
    prices = {model: (p.input, p.output) for model, p in parse_price_table(settings.AI_LLM_PRICES_USD_PER_MILLION).items()}
    return ModelRouter.from_settings(settings, plans=[t.value for t in Tier], prices=prices)


def describe_routing(router: ModelRouter | None) -> dict[str, object]:
    """The admin page's routing section."""
    if router is None:
        return {"enabled": False, "detail": "AI_ROUTING_TIERS is empty: every call uses its role's model"}
    return router.describe()
