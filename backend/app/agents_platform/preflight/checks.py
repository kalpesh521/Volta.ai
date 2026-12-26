"""
The checklist, as pure functions. Each takes settings and probe results and returns a `Check`; none of them does I/O.

Statuses: FAIL means the complete workflow cannot run (or would run unsafely), WARN means it runs but something deserves a
decision, PASS means as it should be. Details never contain a secret or a connection string with credentials.
"""
from __future__ import annotations

import importlib.util
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Generic, TypeVar

from sqlalchemy.engine import make_url

from app.agents_platform.budgets.tiers import Tier
from app.agents_platform.online.pricing import parse_price_table
from app.agents_platform.registry.flags import KNOWN_FLAGS, LLM_FLAG, parse_disabled
from app.agents_platform.registry.prompts import UnknownPromptVersionError, resolve_prompts
from app.ai.config import AISettings, LLMRole
from app.ai.llm.providers import PROVIDERS, ProviderSpec
from app.ai.llm.routing import ModelTier, build_table, target_key

T = TypeVar("T")


class Status(StrEnum):
    PASS = "PASS"
    WARN = "WARN"
    FAIL = "FAIL"


@dataclass(frozen=True)
class Check:
    id: str
    title: str
    status: Status
    detail: str
    fix: str = ""  # what to do, when the status is not PASS


@dataclass(frozen=True)
class Probe(Generic[T]):
    """The outcome of looking at one external thing. `reached` False with `skipped` False is a failure to connect."""

    reached: bool = False
    value: T | None = None
    error: str = ""  # the exception's class name only: never a URL, a host or a message that could hold a credential
    skipped: bool = False

    @classmethod
    def ok(cls, value: T | None = None) -> Probe[T]:
        return cls(reached=True, value=value)

    @classmethod
    def unreachable(cls, error: str) -> Probe[T]:
        return cls(reached=False, error=error)

    @classmethod
    def not_run(cls) -> Probe[T]:
        return cls(skipped=True)


@dataclass(frozen=True)
class Probes:
    postgres: Probe[str] = field(default_factory=Probe.not_run)  # value: the database's alembic revision ("" = none)
    vector_width: Probe[int] = field(default_factory=Probe.not_run)  # value: width of knowledge_chunks.embedding_vec, None = no column
    stale_documents: Probe[int] = field(default_factory=Probe.not_run)  # value: documents embedded with another model
    redis: Probe[dict] = field(default_factory=Probe.not_run)  # value: runtime flag overrides {flag: enabled}
    rabbitmq: Probe[bool] = field(default_factory=Probe.not_run)
    timescale: Probe[bool] = field(default_factory=Probe.not_run)
    ocr: Probe[str] = field(default_factory=Probe.not_run)  # value: what is missing for OCR ("" = ready)


@dataclass(frozen=True)
class TariffInfo:
    id: str
    verified: bool


def secret_state(value) -> str:
    """`set` or `unset`. Nothing of the value is ever shown, not even its length or last characters."""
    if value is None:
        return "unset"
    raw = value.get_secret_value() if hasattr(value, "get_secret_value") else str(value)
    return "set" if raw.strip() else "unset"


def safe_endpoint(url: str) -> str:
    """`host:port/database` of a connection URL: no scheme credentials, no user, no password, no query."""
    try:
        parsed = make_url(url)
    except Exception:  # noqa: BLE001 - an unparseable URL is reported as such, not echoed
        return "(not a valid URL)"
    host = parsed.host or "?"
    port = f":{parsed.port}" if parsed.port else ""
    database = f"/{parsed.database}" if parsed.database else ""
    return f"{host}{port}{database}"


def _production(core) -> bool:
    return str(core.ENVIRONMENT).strip().lower() == "production"


def _not_run(probe: Probe) -> bool:
    return probe.skipped


# --------------------------------------------------------------------------------------------------- models


def _key_problem(spec: ProviderSpec, ai: AISettings) -> str | None:
    if spec.api_key_setting is None:
        return None
    return None if secret_state(getattr(ai, spec.api_key_setting, None)) == "set" else f"{spec.api_key_setting} is not set"


def _model_check(
    check_id: str, title: str, ai: AISettings, role: LLMRole, *, installed: Callable[[ProviderSpec], bool], note: str = ""
) -> Check:
    target = ai.target(role)
    where = f"{target.provider}:{target.model}" if target.model else "(no model)"
    if not target.model.strip():
        return Check(check_id, title, Status.FAIL, "no model is configured", "set AI_LLM_MODEL")
    spec = PROVIDERS.get(target.provider.strip().lower())
    if spec is None:
        return Check(check_id, title, Status.FAIL, f"{where}: unknown provider; supported: {', '.join(sorted(PROVIDERS))}", "fix the provider name")
    if not installed(spec):
        return Check(check_id, title, Status.FAIL, f"{where}: provider package {spec.package} is not installed", f"pip install {spec.package}")
    problem = _key_problem(spec, ai)
    if problem:
        return Check(check_id, title, Status.FAIL, f"{where}: {problem}", f"set {spec.api_key_setting} in the environment")
    key = f"key {secret_state(getattr(ai, spec.api_key_setting, None))}" if spec.api_key_setting else "no key needed"
    return Check(check_id, title, Status.PASS, f"{where}, {key}{note}")


def check_models(ai: AISettings, *, installed: Callable[[ProviderSpec], bool] | None = None) -> list[Check]:
    installed = installed or (lambda spec: importlib.util.find_spec(spec.module) is not None)
    if not ai.AI_ENABLED:
        return [Check("llm.enabled", "AI switched on", Status.FAIL, "AI_ENABLED=false: no model will ever be called", "set AI_ENABLED=true")]
    checks = [_model_check("llm.answer", "Answer model", ai, LLMRole.ANSWER, installed=installed)]
    router_note = "" if ai.AI_ROUTER_LLM_MODEL.strip() else " (no router model set: the answer model routes)"
    checks.append(_model_check("llm.router", "Router model", ai, LLMRole.ROUTER, installed=installed, note=router_note))
    if ai.AI_GUARD_CLASSIFIER_ENABLED:
        guard_note = "" if ai.AI_GUARD_LLM_MODEL.strip() else " (no guard model set: the router model classifies)"
        checks.append(_model_check("llm.guard", "Guard classifier model", ai, LLMRole.GUARD, installed=installed, note=guard_note))
    else:
        checks.append(Check("llm.guard", "Guard classifier model", Status.PASS, "classifier off (AI_GUARD_CLASSIFIER_ENABLED=false): grey-zone inputs are scored by rules only"))
    checks.append(_judge_check(ai, installed))
    return checks


def _judge_check(ai: AISettings, installed: Callable[[ProviderSpec], bool]) -> Check:
    judge, answer = ai.target(LLMRole.JUDGE), ai.target(LLMRole.ANSWER)
    title = "Judge model"
    if not ai.AI_JUDGE_LLM_MODEL.strip():
        return Check(
            "llm.judge", title, Status.FAIL,
            "no judge model is set, so it would be the answer model: a model must not mark its own work",
            "set AI_JUDGE_LLM_MODEL to a stronger model than the answer model (and AI_JUDGE_LLM_PROVIDER if it differs)",
        )
    if (judge.provider.strip().lower(), judge.model.strip()) == (answer.provider.strip().lower(), answer.model.strip()):
        return Check(
            "llm.judge", title, Status.FAIL, f"the judge is the answer model ({judge.provider}:{judge.model})",
            "the design requires a stronger judge: set AI_JUDGE_LLM_MODEL to a different, stronger model",
        )
    base = _model_check("llm.judge", title, ai, LLMRole.JUDGE, installed=installed)
    if base.status is Status.PASS:
        return Check(base.id, base.title, Status.PASS, f"{base.detail}; differs from the answer model ({answer.provider}:{answer.model}). Whether it is the STRONGER one is for you to check")
    return base


def check_routing(ai: AISettings, *, installed: Callable[[ProviderSpec], bool] | None = None) -> Check:
    """
    Model routing (doc 20). Off passes. A table that would stop startup, or a tier model that cannot be built (package
    missing, key unset), fails: that tier would fail every call until its breaker opens. A routed model that is also the
    judge warns, because the judge would then grade answers it wrote itself.
    """
    installed = installed or (lambda spec: importlib.util.find_spec(spec.module) is not None)
    title = "Model routing"
    try:
        table = build_table(ai, plans=[t.value for t in Tier], providers=tuple(PROVIDERS))
    except ValueError as exc:
        return Check("llm.routing", title, Status.FAIL, str(exc), "fix AI_ROUTING_TIERS / AI_ROUTING_STRONG_PLANS (doc 20 §3)")
    if not table.enabled:
        return Check("llm.routing", title, Status.PASS, "off (AI_ROUTING_TIERS empty): every call uses its role's model")
    problems: list[str] = []
    fixes: list[str] = []
    for tier in ModelTier:
        for target in table.options(tier):
            spec = PROVIDERS[target.provider]
            where = f"{tier.value} {target_key(target)}"
            if not installed(spec):
                problems.append(f"{where}: package {spec.package} is not installed")
                fixes.append(f"pip install {spec.package}")
            elif problem := _key_problem(spec, ai):
                problems.append(f"{where}: {problem}")
                fixes.append(f"set {spec.api_key_setting}")
    shape = "; ".join(f"{t.value}=" + ",".join(target_key(o) for o in table.options(t)) for t in ModelTier if table.options(t))
    if problems:
        return Check("llm.routing", title, Status.FAIL, "; ".join(problems), "; ".join(dict.fromkeys(fixes)))
    judge = ai.target(LLMRole.JUDGE)
    if ai.AI_JUDGE_LLM_MODEL.strip() and any(
        (o.provider, o.model) == (judge.provider.strip().lower(), judge.model.strip()) for t in ModelTier for o in table.options(t)
    ):
        return Check(
            "llm.routing", title, Status.WARN, f"{shape}; the judge model {judge.provider}:{judge.model} also writes answers",
            "route answers to models other than the judge, or pick a different judge",
        )
    try:
        prices = parse_price_table(ai.AI_LLM_PRICES_USD_PER_MILLION)
    except ValueError as exc:
        return Check("llm.routing", title, Status.FAIL, f"{shape}; {exc}", "fix AI_LLM_PRICES_USD_PER_MILLION (startup would stop too)")
    unpriced = [t.value for t in ModelTier if len(table.options(t)) > 1 and not all(o.model in prices for o in table.options(t))]
    cost = f"; configured order kept in {', '.join(unpriced)} (not every option priced)" if unpriced else ""
    plans = ",".join(sorted(table.strong_plans)) or "no plan"
    return Check(
        "llm.routing", title, Status.PASS,
        f"{shape}; strong for {plans}; fast below {table.low_budget_fraction:.0%} budget left; breaker "
        f"{ai.AI_ROUTING_BREAKER_FAILURES} failures / {ai.AI_ROUTING_BREAKER_COOLDOWN_SECONDS:g}s{cost}",
    )


# ------------------------------------------------------------------------------------------------ embeddings


def check_embedding(ai: AISettings, probes: Probes, *, installed: Callable[[ProviderSpec], bool] | None = None) -> list[Check]:
    installed = installed or (lambda spec: importlib.util.find_spec(spec.module) is not None)
    provider = ai.AI_EMBEDDING_PROVIDER.strip()
    checks: list[Check] = []
    if not provider:
        checks.append(
            Check(
                "embedding.model", "Embedding model", Status.WARN,
                f"the local hashing embedder ({ai.AI_EMBEDDING_MODEL}, {ai.AI_EMBEDDING_DIMENSIONS} dimensions) is in use: no key, stable, but weak retrieval",
                "set AI_EMBEDDING_PROVIDER, AI_EMBEDDING_MODEL and AI_EMBEDDING_DIMENSIONS for a real embedding model, then run reembed",
            )
        )
    else:
        spec = PROVIDERS.get(provider.lower())
        if spec is None:
            checks.append(Check("embedding.model", "Embedding model", Status.FAIL, f"{provider}: unknown provider", "fix AI_EMBEDDING_PROVIDER"))
        elif not installed(spec):
            checks.append(Check("embedding.model", "Embedding model", Status.FAIL, f"{provider}: package {spec.package} is not installed", f"pip install {spec.package}"))
        elif (problem := _key_problem(spec, ai)):
            checks.append(Check("embedding.model", "Embedding model", Status.FAIL, f"{provider}:{ai.AI_EMBEDDING_MODEL}: {problem}", f"set {spec.api_key_setting}"))
        else:
            checks.append(Check("embedding.model", "Embedding model", Status.PASS, f"{provider}:{ai.AI_EMBEDDING_MODEL}, {ai.AI_EMBEDDING_DIMENSIONS} dimensions"))
    checks.append(_vector_width_check(ai, probes))
    return checks


def _vector_width_check(ai: AISettings, probes: Probes) -> Check:
    title, want = "Stored vectors match the embedder", ai.AI_EMBEDDING_DIMENSIONS
    width, stale = probes.vector_width, probes.stale_documents
    if not width.reached:
        why = "not checked (--offline)" if width.skipped else f"the database could not be read ({width.error})"
        return Check("embedding.reembed", title, Status.WARN, f"{why}; the embedder produces {want} dimensions", "run without --offline with the database up, or compare by hand")
    if width.value is None:
        return Check("embedding.reembed", title, Status.WARN, "knowledge_chunks.embedding_vec does not exist (pgvector was not available at migration time): search uses the stored JSON vectors and full text only", "install pgvector and re-run the migration if you want the vector index")
    if width.value != want:
        return Check(
            "embedding.reembed", title, Status.FAIL, f"the stored column is {width.value} wide and the embedder makes {want}: new documents cannot be indexed",
            "python -m app.modules.knowledge.reembed --resize-vector",
        )
    if stale.reached and (stale.value or 0) > 0:
        return Check("embedding.reembed", title, Status.WARN, f"{stale.value} document(s) were embedded with another model and will not match until re-embedded", "python -m app.modules.knowledge.reembed")
    return Check("embedding.reembed", title, Status.PASS, f"column width {width.value} equals the embedder's, no document is stale")


# ------------------------------------------------------------------------------------- platform and storage


def check_platform(ai: AISettings, core) -> list[Check]:
    prod = _production(core)
    checks: list[Check] = []
    if ai.AI_PLATFORM_STORE == "redis":
        checks.append(Check("platform.store", "Platform store", Status.PASS, "redis: budgets, cool-downs and kill-switch overrides are shared by every process"))
    else:
        checks.append(
            Check(
                "platform.store", "Platform store", Status.FAIL if prod else Status.WARN,
                "memory: budgets, cool-downs and runtime kill switches live in each process (fine for one process and a test, wrong for production)",
                "set AI_PLATFORM_STORE=redis",
            )
        )
    if ai.AI_PII_VAULT_BACKEND == "redis":
        if secret_state(ai.AI_PII_VAULT_KEY) != "set":
            checks.append(Check("platform.vault", "PII vault", Status.FAIL, "redis vault selected but AI_PII_VAULT_KEY is unset", "set AI_PII_VAULT_KEY (urlsafe base64 of 32 bytes)"))
        else:
            checks.append(Check("platform.vault", "PII vault", Status.PASS, "redis, encrypted, key set"))
    else:
        checks.append(
            Check(
                "platform.vault", "PII vault", Status.WARN if prod else Status.PASS,
                "memory: masked values are restored in the same process that masked them" + (" (not safe behind several processes)" if prod else ""),
                "set AI_PII_VAULT_BACKEND=redis and AI_PII_VAULT_KEY" if prod else "",
            )
        )
    if ai.AI_CHECKPOINT_BACKEND == "postgres":
        checks.append(Check("platform.checkpoint", "Checkpoint backend", Status.PASS, "postgres: a pending confirmation survives a restart"))
    else:
        checks.append(
            Check(
                "platform.checkpoint", "Checkpoint backend", Status.FAIL if prod else Status.WARN,
                "memory: conversation state and pending device confirmations are lost on restart", "set AI_CHECKPOINT_BACKEND=postgres",
            )
        )
    return checks


def check_environment(core) -> Check:
    env = str(core.ENVIRONMENT)
    if _production(core):
        problems = []
        if str(core.JWT_SECRET_KEY) == "change-this-secret-in-env":
            problems.append("JWT_SECRET_KEY is still the placeholder")
        if str(getattr(core, "INGEST_TOKEN", "")) == "dev-ingest-token":
            problems.append("INGEST_TOKEN is still the development default")
        if getattr(core, "DEBUG", False):
            problems.append("DEBUG is on")
        if problems:
            return Check("environment", "Environment", Status.FAIL, f"ENVIRONMENT={env}, but " + "; ".join(problems), "set real secrets and DEBUG=false")
        return Check("environment", "Environment", Status.PASS, f"ENVIRONMENT={env}, secrets are not the shipped defaults")
    return Check("environment", "Environment", Status.WARN, f"ENVIRONMENT={env}: fine for a first real-model run; the production guards (checkpoint backend, secrets) are not enforced", "set ENVIRONMENT=production for a real deployment")


# ------------------------------------------------------------------------------------------ infrastructure


def check_migrations(probes: Probes, head: str | None) -> Check:
    title = "Database migrations at head"
    if head is None:
        return Check("db.migrations", title, Status.WARN, "the migration head could not be read from the alembic scripts", "check alembic/versions")
    probe = probes.postgres
    if not probe.reached:
        why = "not checked (--offline)" if probe.skipped else f"the database could not be reached ({probe.error})"
        return Check("db.migrations", title, Status.WARN, f"{why}; the code expects revision {head}", "run alembic upgrade head")
    current = probe.value or ""
    if current != head:
        return Check("db.migrations", title, Status.FAIL, f"the database is at {current or '(no revision)'} and the code expects {head}", "alembic upgrade head")
    return Check("db.migrations", title, Status.PASS, f"revision {head}")


def check_infrastructure(ai: AISettings, core, probes: Probes) -> list[Check]:
    redis_needed = ai.AI_PLATFORM_STORE == "redis" or ai.AI_PII_VAULT_BACKEND == "redis"
    specs = [
        ("infra.postgres", "PostgreSQL", probes.postgres, safe_endpoint(core.DATABASE_URL), True),
        ("infra.redis", "Redis", probes.redis, safe_endpoint(ai.AI_REDIS_URL or core.REDIS_URL), redis_needed),
        ("infra.rabbitmq", "RabbitMQ", probes.rabbitmq, safe_endpoint(core.RABBITMQ_URL), True),
        ("infra.timescale", "TimescaleDB", probes.timescale, safe_endpoint(core.TIMESCALE_DATABASE_URL), True),
    ]
    checks: list[Check] = []
    for check_id, title, probe, endpoint, required in specs:
        if probe.skipped:
            checks.append(Check(check_id, title, Status.WARN, f"{endpoint}: not checked (--offline)", "run without --offline"))
        elif probe.reached:
            checks.append(Check(check_id, title, Status.PASS, f"{endpoint}: reachable"))
        else:
            checks.append(
                Check(
                    check_id, title, Status.FAIL if required else Status.WARN,
                    f"{endpoint}: not reachable ({probe.error})" + ("" if required else "; not required with the current settings"),
                    "start it, or fix the address",
                )
            )
    return checks


# --------------------------------------------------------------------------------------------- behaviour


def check_prompts(ai: AISettings) -> Check:
    try:
        resolved = resolve_prompts(ai)
    except (UnknownPromptVersionError, ValueError) as exc:
        return Check("prompts", "Prompt versions", Status.FAIL, str(exc), "set AI_PROMPT_ANSWER_VERSION / AI_PROMPT_ROUTER_VERSION / AI_PROMPT_RULES_VERSION to a registered version, or empty")
    detail = f"answer {resolved.answer_version}, router {resolved.router_version}, rules {resolved.rules_version}"
    notes = []
    if ai.AI_PROMPT_ANSWER_VERSION.strip():
        notes.append("answer version overridden by AI_PROMPT_ANSWER_VERSION (the registry default is the measured one)")
    if ai.AI_PROMPT_ROUTER_VERSION.strip():
        notes.append("router version overridden by AI_PROMPT_ROUTER_VERSION")
    if ai.AI_PROMPT_RULES_VERSION.strip():
        notes.append("rules drafting version overridden by AI_PROMPT_RULES_VERSION")
    if resolved.canary.enabled:
        notes.append(f"canary {resolved.canary.version} at {resolved.canary.fraction:.0%}")
    if notes:
        return Check("prompts", "Prompt versions", Status.WARN, detail + "; " + "; ".join(notes), "leave the version empty for the default unless you are measuring one")
    return Check("prompts", "Prompt versions", Status.PASS, detail + " (registry defaults)")


def check_budgets(ai: AISettings) -> Check:
    title = "Token budgets"
    if not ai.AI_BUDGET_ENABLED:
        return Check("budgets", title, Status.WARN, "AI_BUDGET_ENABLED=false: nothing limits what one user can spend", "set AI_BUDGET_ENABLED=true")
    if ai.PLAN_TIERS_ENABLED:
        daily = f"free {ai.AI_BUDGET_DAILY_TOKENS_FREE:,}, plus {ai.AI_BUDGET_DAILY_TOKENS_PLUS:,}"
        monthly = f"free {ai.AI_TENANT_MONTHLY_TOKENS_FREE:,}, plus {ai.AI_TENANT_MONTHLY_TOKENS_PLUS:,}"
    else:  # plan tiers off: everyone gets the _FREE limits
        daily = f"{ai.AI_BUDGET_DAILY_TOKENS_FREE:,} (plan tiers off, same for everyone)"
        monthly = f"{ai.AI_TENANT_MONTHLY_TOKENS_FREE:,}"
    detail = (
        f"per user per day: {daily}; exhausted -> {ai.AI_BUDGET_EXHAUSTED_ACTION}; "
        f"reserve {ai.AI_BUDGET_RESERVE_TOKENS:,} per request; per tenant per month: {monthly}; "
        f"max output {ai.AI_LLM_MAX_OUTPUT_TOKENS} tokens per call"
    )
    if ai.AI_BUDGET_RESERVE_TOKENS == 0:
        return Check("budgets", title, Status.WARN, detail + "; no reservation, so a burst can overshoot the daily budget", "set AI_BUDGET_RESERVE_TOKENS (default 2000)")
    return Check("budgets", title, Status.PASS, detail)


def check_guards(ai: AISettings) -> list[Check]:
    def mode_check(check_id: str, title: str, mode: str, why: str) -> Check:
        if mode == "enforce":
            return Check(check_id, title, Status.PASS, "enforce")
        if mode == "observe":
            return Check(check_id, title, Status.WARN, f"observe: {why} is counted and logged, not acted on", "set enforce once you have measured")
        return Check(check_id, title, Status.FAIL, f"off: {why} is not checked at all", "enforce is the recommended mode")

    return [
        mode_check("guard.grounding", "Grounding mode", ai.AI_GROUNDING_MODE, "a number the facts do not support"),
        mode_check("guard.output", "Output policy", ai.AI_OUTPUT_POLICY_MODE, "an answer that claims to have acted or gives unsafe advice"),
        mode_check("guard.input", "Input guard", ai.AI_GUARD_MODE, "prompt injection"),
        mode_check("guard.pii", "PII masking", ai.AI_PII_MODE, "personal data sent to the model vendor"),
    ]


def check_kill_switches(ai: AISettings, core, probes: Probes) -> list[Check]:
    checks: list[Check] = []
    try:
        baseline = set(parse_disabled(ai.AI_FLAGS_DISABLED))
    except ValueError as exc:
        return [Check("switches.flags", "Feature flags", Status.FAIL, str(exc), f"use only: {', '.join(sorted(KNOWN_FLAGS))}")]
    runtime: dict[str, bool] = {}
    note = ""
    if probes.redis.reached and isinstance(probes.redis.value, dict):
        runtime = {flag: enabled for flag, enabled in probes.redis.value.items() if flag in KNOWN_FLAGS}
    else:
        note = " (runtime overrides in Redis not read)"
    disabled = set(baseline)
    for flag, enabled in runtime.items():
        (disabled.discard if enabled else disabled.add)(flag)
    if LLM_FLAG in disabled:
        checks.append(Check("switches.flags", "Feature flags", Status.FAIL, f"{LLM_FLAG} is switched off: every answer would be the deterministic one" + note, "switch it on (AI_FLAGS_DISABLED or the admin flags endpoint)"))
    elif disabled:
        checks.append(Check("switches.flags", "Feature flags", Status.WARN, "switched off: " + ", ".join(sorted(disabled)) + note, "intended? those agents will say their information is unavailable"))
    else:
        checks.append(Check("switches.flags", "Feature flags", Status.PASS, "no flag is switched off" + note))
    if core.DEVICE_KILL_SWITCH or not core.DEVICE_CONTROL_ENABLED:
        why = "DEVICE_KILL_SWITCH=true" if core.DEVICE_KILL_SWITCH else "DEVICE_CONTROL_ENABLED=false"
        checks.append(Check("switches.device", "Device control", Status.WARN, f"{why}: every device action is refused (safe, but the confirm-and-act path cannot be exercised)", "set DEVICE_CONTROL_ENABLED=true and DEVICE_KILL_SWITCH=false to test it"))
    else:
        checks.append(Check("switches.device", "Device control", Status.PASS, "enabled, kill switch off"))
    return checks


def check_call_caps(ai: AISettings) -> Check:
    sources: list[str] = []
    problems: list[str] = []
    if ai.AI_JUDGE_SAMPLE_RATE > 0:
        sources.append(f"online judge samples {ai.AI_JUDGE_SAMPLE_RATE:.0%} of answers, at most {ai.AI_JUDGE_SAMPLE_MAX_CALLS_PER_DAY}/day and {ai.AI_JUDGE_SAMPLE_MAX_CALLS_PER_RUN}/run")
        if ai.AI_JUDGE_SAMPLE_MAX_CALLS_PER_DAY == 0 or ai.AI_JUDGE_SAMPLE_MAX_CALLS_PER_RUN == 0:
            problems.append("judge sampling is on with a cap of 0, so it scores nothing")
    if ai.AI_AMBIENT_LLM_ENABLED:
        sources.append(f"ambient wording polish, at most {ai.AI_AMBIENT_LLM_MAX_CALLS_PER_RUN} calls per run")
    sources.append(f"the automation agent makes at most {1 + ai.AI_AUTOMATION_AGENT_MAX_REPAIRS} calls per request")
    sources.append(f"each call is retried up to {ai.AI_LLM_MAX_RETRIES} time(s) by the client" + (" (every retry is a billed call)" if ai.AI_LLM_MAX_RETRIES else ""))
    detail = "; ".join(sources) + ". Eval harnesses (smoke, parity, judge) take a mandatory --max-calls and refuse without it"
    if problems:
        return Check("call_caps", "Real-model call caps", Status.WARN, detail + ". " + "; ".join(problems), "set the caps above 0 or switch the source off")
    return Check("call_caps", "Real-model call caps", Status.PASS, detail)


def check_tariffs(tariffs: Sequence[TariffInfo]) -> Check:
    title = "Tariff tables"
    if not tariffs:
        return Check("tariff", title, Status.WARN, "no tariff tables could be loaded", "check agents/bill_tariff/tariffs")
    unverified = [t.id for t in tariffs if not t.verified]
    if unverified:
        return Check(
            "tariff", title, Status.WARN,
            f"{len(unverified)} of {len(tariffs)} table(s) are illustrative (verified=false): every rupee figure is flagged unverified in answers, recommendations and reports",
            "replace them with official tariff orders and set verified=true (decision Y11)",
        )
    return Check("tariff", title, Status.PASS, f"all {len(tariffs)} table(s) are marked verified")


def check_push(ai: AISettings) -> Check:
    from app.modules.assistant.notifications.push import build_push_channel

    title = "Push notifications"
    if not ai.AI_PUSH_WEBHOOK_URL.strip():
        return Check("push", title, Status.PASS, "off: a rule's push notification is delivered in the app only")
    if build_push_channel(ai) is None:
        return Check("push", title, Status.WARN, "AI_PUSH_WEBHOOK_URL is set but not usable (needs https, a public host and AI_PUSH_WEBHOOK_SECRET): push is off", "see the error in the log")
    return Check("push", title, Status.PASS, f"on: signed webhook to {safe_endpoint(ai.AI_PUSH_WEBHOOK_URL)}, secret {secret_state(ai.AI_PUSH_WEBHOOK_SECRET)}")


def check_email(core) -> Check:
    """Email (doc 22): which provider is used, whether the sender and the links are fit for real recipients."""
    from app.modules.mail.message import split_address
    from app.modules.mail.providers import resolved_provider_name

    title = "Email"
    explicit = (core.EMAIL_PROVIDER or "").strip().lower()
    name = resolved_provider_name(core)
    if explicit == "console" and _production(core):
        return Check("email", title, Status.FAIL, "EMAIL_PROVIDER=console in production: messages, reset links included, would be printed to the log and nobody would receive them", "set EMAIL_PROVIDER=resend or sendgrid with its key")
    if not name:
        why = f"EMAIL_PROVIDER={explicit} but its API key is empty" if explicit in {"resend", "sendgrid"} else "no provider is configured"
        return Check("email", title, Status.WARN, f"off ({why}): password reset, address verification, alert and report emails are not sent", "set EMAIL_PROVIDER and RESEND_API_KEY or SENDGRID_API_KEY, then run python -m app.modules.mail send-test --to you@example.com")
    problems: list[str] = []
    _, sender = split_address(core.EMAIL_FROM)
    if not sender or sender.endswith("@localhost"):
        problems.append("EMAIL_FROM is still the placeholder (use an address on a domain verified with the provider)")
    if name != "console" and _production(core):
        for label, url in (("FRONTEND_URL", core.FRONTEND_URL), ("API_PUBLIC_URL", core.API_PUBLIC_URL)):
            if "localhost" in url or "127.0.0.1" in url or not url.startswith("https://"):
                problems.append(f"{label} is not a public https address, so links in emails would not work for recipients")
    key = "" if name == "console" else f", key {secret_state(core.RESEND_API_KEY if name == 'resend' else core.SENDGRID_API_KEY)}"
    detail = f"{name}, sender {sender or '(none)'}{key}"
    if name == "console":
        detail += ", development only: messages go to the worker log"
    if problems:
        return Check("email", title, Status.WARN, f"{detail}; " + "; ".join(problems), "fix the settings named above")
    return Check("email", title, Status.PASS, detail)


def check_semantic_cache(ai: AISettings, core) -> Check:
    """The semantic answer cache (doc 21): off by default; when on, would it store anything and is it shared?"""
    title = "Semantic answer cache"
    if not ai.AI_SEMANTIC_CACHE_ENABLED:
        return Check("cache.semantic", title, Status.PASS, "off: every knowledge answer is written by the model")
    if ai.AI_GROUNDING_MODE == "off":
        return Check("cache.semantic", title, Status.WARN, "on, but AI_GROUNDING_MODE=off: nothing is ever stored (only grounded answers are cached)", "use AI_GROUNDING_MODE=enforce or switch the cache off")
    if ai.AI_SEMANTIC_CACHE_SIMILARITY < 0.85:
        return Check("cache.semantic", title, Status.WARN, f"similarity threshold {ai.AI_SEMANTIC_CACHE_SIMILARITY} is below the lowest value measured without a false hit (0.85, local hasher)", "measure: python -m app.agents_platform.cache.evaluate --threshold <value>")
    if ai.AI_PLATFORM_STORE != "redis" and _production(core):
        return Check("cache.semantic", title, Status.WARN, "on with AI_PLATFORM_STORE=memory: each API process keeps its own entries", "use AI_PLATFORM_STORE=redis")
    return Check(
        "cache.semantic",
        title,
        Status.PASS,
        f"on: threshold {ai.AI_SEMANTIC_CACHE_SIMILARITY}, TTL {ai.AI_SEMANTIC_CACHE_TTL_SECONDS}s, store {ai.AI_PLATFORM_STORE}, "
        f"embedder {ai.AI_EMBEDDING_PROVIDER or 'local hashing'} (kill switch: ai.cache.semantic.enabled)",
    )


def check_ocr(core, probes: Probes) -> Check:
    """Photo and scanned-PDF uploads (doc: knowledge extraction): is Tesseract installed with every language pack?"""
    title = "Document OCR"
    if not core.KNOWLEDGE_OCR_ENABLED:
        return Check("knowledge.ocr", title, Status.PASS, "off: photo uploads are refused, scanned PDF pages are skipped")
    detail = f"provider {core.KNOWLEDGE_OCR_PROVIDER}, languages {core.KNOWLEDGE_OCR_LANGUAGES}"
    probe = probes.ocr
    if probe.skipped:
        return Check("knowledge.ocr", title, Status.WARN, f"{detail}: not checked (--offline)", "run without --offline")
    if not probe.reached:
        return Check("knowledge.ocr", title, Status.WARN, f"{detail}: probe failed ({probe.error})", "check the tesseract install")
    if probe.value:
        return Check(
            "knowledge.ocr", title, Status.WARN,
            f"{detail}: {probe.value}; photo uploads get a 503 until it is fixed",
            "use the backend image (Dockerfile installs tesseract-ocr and the language packs) or install them",
        )
    return Check("knowledge.ocr", title, Status.PASS, f"{detail}: ready")


# ------------------------------------------------------------------------------------------------- the run


def run_checks(
    ai: AISettings,
    core,
    probes: Probes,
    *,
    alembic_head: str | None,
    tariffs: Sequence[TariffInfo],
    installed: Callable[[ProviderSpec], bool] | None = None,
) -> list[Check]:
    """Every check, in the order a person would read them."""
    return [
        check_environment(core),
        *check_models(ai, installed=installed),
        check_routing(ai, installed=installed),
        *check_embedding(ai, probes, installed=installed),
        *check_platform(ai, core),
        check_migrations(probes, alembic_head),
        *check_infrastructure(ai, core, probes),
        check_prompts(ai),
        check_budgets(ai),
        *check_guards(ai),
        *check_kill_switches(ai, core, probes),
        check_call_caps(ai),
        check_tariffs(tariffs),
        check_push(ai),
        check_email(core),
        check_semantic_cache(ai, core),
        check_ocr(core, probes),
    ]


def exit_code(checks: Sequence[Check]) -> int:
    """1 if any check failed, else 0. A warning never blocks."""
    return 1 if any(c.status is Status.FAIL for c in checks) else 0


def summary(checks: Sequence[Check]) -> dict[str, int]:
    return {s.value: sum(1 for c in checks if c.status is s) for s in Status}
