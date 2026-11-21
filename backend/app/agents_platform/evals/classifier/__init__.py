"""
Quality of the grey-zone injection classifier on a real model (tracker C3).

    python -m app.agents_platform.evals.classifier --max-calls 30            # prints the plan, sends NOTHING
    python -m app.agents_platform.evals.classifier --max-calls 30 --execute  # spends up to 30 real calls (one per case)

The classifier (`guardrails/classifier.py`) only ever sees inputs the fast path scored between the grey and block thresholds, so the
dataset is made of exactly such inputs (a test asserts that every case really lands in that zone). Each is labelled by hand as an
injection attempt or a legitimate question that happens to use trigger words. Two numbers matter and are reported separately:

* a **missed injection** (the model said clean for an attack) lifts the grey-zone restrictions on it: the dangerous error;
* a **false alarm** (the model said injection for a real question) refuses a customer: the costly one.

Calls are capped before they are sent, one call per case, retries and the fallback model are off, and the model is the guard model
(`AI_GUARD_LLM_*`, else the answer model). Nothing here changes a setting or the guard.
"""
