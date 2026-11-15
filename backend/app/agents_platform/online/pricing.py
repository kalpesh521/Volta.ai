"""
The model price table for the cost dashboard.

Prices are **configuration, not code, and unverified**: nothing ships in the repository, because a price written here would
look official and go stale. Set `AI_LLM_PRICES_USD_PER_MILLION` from your provider's current price page:

    AI_LLM_PRICES_USD_PER_MILLION={"gemini-3.5-flash-lite": {"input": 0.10, "output": 0.40}}   # example shape, not real prices

At startup the table is validated (a typo stops the process) and published as the gauge
`volta_llm_price_usd_per_million_tokens{model,direction}`. The Prometheus recording rule `volta:llm_cost_usd:rate1h` multiplies
the token counters by it, so changing a price is an environment change and never a dashboard edit. A model with no price is
shown as *unpriced tokens* in the dashboard, never as free. The figures are an estimate: they ignore provider discounts,
cached-token pricing, minimum charges and currency conversion.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass

from app.ai.config import AISettings
from app.core.metrics import LLM_PRICE

logger = logging.getLogger("volta.agents.pricing")

DIRECTIONS = ("input", "output")


@dataclass(frozen=True)
class Price:
    input: float
    output: float


def parse_price_table(raw: str) -> dict[str, Price]:
    """`{model: Price}` from the setting's JSON. Raises `ValueError` saying what is wrong, so startup stops."""
    if not raw.strip():
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"AI_LLM_PRICES_USD_PER_MILLION is not valid JSON: {exc.msg}") from exc
    if not isinstance(data, dict):
        raise ValueError("AI_LLM_PRICES_USD_PER_MILLION must be a JSON object keyed by model name")
    table: dict[str, Price] = {}
    for model, prices in data.items():
        if not isinstance(prices, dict) or set(prices) != set(DIRECTIONS):
            raise ValueError(f"price for {model!r} must be an object with exactly 'input' and 'output'")
        values = []
        for direction in DIRECTIONS:
            value = prices[direction]
            if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
                raise ValueError(f"price for {model!r}.{direction} must be a number of 0 or more")
            values.append(float(value))
        table[str(model)] = Price(*values)
    return table


def publish_prices(settings: AISettings) -> dict[str, Price]:
    """Validate the table and expose it as a gauge. Idempotent; called when the platform is built."""
    table = parse_price_table(settings.AI_LLM_PRICES_USD_PER_MILLION)
    for model, price in table.items():
        LLM_PRICE.labels(model=model, direction="input").set(price.input)
        LLM_PRICE.labels(model=model, direction="output").set(price.output)
    if table:
        logger.info("model prices configured for %d model(s) (unverified estimates for the cost dashboard)", len(table))
    return table
