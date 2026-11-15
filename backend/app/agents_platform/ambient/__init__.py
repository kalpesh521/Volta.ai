"""
Ambient agents (Phase 4, tracker 4.4): work done for a household without being asked.

* `recommender/`  daily: forecast + optimizer + recent history become at most three ranked, de-duplicated tips.
* `reporter/`     weekly and monthly: history aggregates, a bill estimate and a short narrative per household.

Both follow the platform's shape: a pure engine that turns data into typed results (its own tests, no database, no
model), a thin adapter that reads through the existing authorised paths, a repository and service for storage, and a
worker that runs them in bounded batches. Numbers come only from engines; a model may at most polish the wording and
only if every number it writes passes the grounding checker (`narration.py`).
"""
