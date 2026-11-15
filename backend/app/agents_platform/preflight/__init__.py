"""
Real-model preflight (supports decision Y12): can the complete workflow run on a real model, and what would surprise you?

    python -m app.agents_platform.preflight                     # check configuration and reachable services; no model call
    python -m app.agents_platform.preflight --offline           # configuration only, touch no network
    python -m app.agents_platform.preflight --json
    python -m app.agents_platform.preflight --ping --max-calls 1   # also ONE tiny real call, through the capped harness

It prints a PASS / WARN / FAIL checklist and exits non-zero on any FAIL (a WARN is something to read, not to block on).

* `checks.py`  pure functions over settings and probe results: no network, no clock, no model. All the judgement is here and
               it is unit-tested with fake settings.
* `probes.py`  the thin I/O: database revision and vector width, Redis, RabbitMQ and TimescaleDB reachability. Each probe has
               a short timeout and never raises; an unreachable service is a result, not a crash.
* `ping.py`    the optional single model call, behind `ModelCallBudget`, refused unless `--max-calls 1` is given.
* `render.py`, `__main__.py`   the checklist text and the command line.

Secrets are never printed: a key is reported as `set` or `unset`, and connection strings are reduced to host, port and database
name (no user, no password).
"""
