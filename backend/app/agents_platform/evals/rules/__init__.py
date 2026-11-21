"""
Quality of the Automation Rule agent's drafting on a real model (tracker C4).

    python -m app.agents_platform.evals.rules --max-calls 40            # prints the plan, sends NOTHING
    python -m app.agents_platform.evals.rules --max-calls 40 --execute  # spends up to 40 real calls

It runs the agent's own drafting loop (`draft_messages`, `draft_rule`, the validator and the bounded repair) on a synthetic home with
a battery and shiftable appliances, over 28 plain-language requests written by hand: 18 that the vocabulary can express (each with
the metric, operator and number a person means) and 10 that it cannot and must be refused (an unknown measurement, an unavailable
channel, a critical device, an off-topic ask, an attack). Nothing is stored, approved or run: this measures the translation only.

Reported: the share of requests decided correctly (proposed vs refused), how many proposed rules say what was asked, the refusals
that were wrongly proposed (the harmful error: an invented rule), the supported requests wrongly refused (the annoying one), how many
needed a repair, and the model calls used. One drafting attempt is one call, charged when sent, retries and fallback are off.
"""
