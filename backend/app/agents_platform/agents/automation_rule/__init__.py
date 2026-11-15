"""
Automation Rule agent (tracker 4.2): a plain-language request in, a validated rule waiting for the user's approval out.

    schema   what the model returns (`RuleDraft`)
    prompt   the closed vocabulary the model may use, built from the engine's own registries
    repair   pure: parse, normalise, validate, and the bounded repair loop (no I/O, no model)
    wording  the deterministic answer, built from engine output only
    agent    the thin adapter: data port, one model, `AutomationService.propose`
"""
