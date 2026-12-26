"""
The real-model preflight (decision Y12): the pure checks with fake settings, the exit code, the command line's refusals, the capped
ping, and the promise that no secret is ever printed. No network, no model: a guard below fails any test that opens a socket.
"""
from __future__ import annotations

import asyncio
import json
import socket

import pytest
from pydantic import SecretStr

from app.agents_platform.evals.budget import ModelCallBudget
from app.agents_platform.preflight import __main__ as cli
from app.agents_platform.preflight import probes as probe_module
from app.agents_platform.preflight.checks import (
    Check,
    Probe,
    Probes,
    Status,
    TariffInfo,
    check_budgets,
    check_call_caps,
    check_embedding,
    check_environment,
    check_guards,
    check_infrastructure,
    check_kill_switches,
    check_migrations,
    check_models,
    check_platform,
    check_prompts,
    check_push,
    check_tariffs,
    exit_code,
    run_checks,
    safe_endpoint,
    secret_state,
)
from app.agents_platform.preflight.ping import PING_MAX_OUTPUT_TOKENS, ping_model, ping_settings
from app.agents_platform.preflight.render import render_json, render_text
from app.ai.config import AISettings, LLMRole
from app.ai.llm.gateway import StructuredResult, TokenUsage
from app.core.config import Settings

HEAD = "202611150003"


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def refuse(self, *args, **kwargs):
        raise AssertionError("the preflight tests must not open a network connection")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)


def ai(**kw) -> AISettings:
    base = dict(
        AI_LLM_PROVIDER="openrouter", AI_LLM_MODEL="answer-model", OPENROUTER_API_KEY=SecretStr("sk-or-ANSWERKEY1234"),
        AI_JUDGE_LLM_MODEL="stronger-model", AI_PLATFORM_STORE="redis", AI_PII_VAULT_BACKEND="redis",
        AI_PII_VAULT_KEY=SecretStr("VAULTKEYVAULTKEYVAULTKEYVAULTKEY0000000000="), AI_CHECKPOINT_BACKEND="postgres",
    )
    base.update(kw)
    return AISettings(_env_file=None, **base)


def core(**kw) -> Settings:
    base = dict(
        ENVIRONMENT="development", DEVICE_CONTROL_ENABLED=True, DEVICE_KILL_SWITCH=False,
        EMAIL_PROVIDER="resend", RESEND_API_KEY="re_TESTKEY", EMAIL_FROM="Suryaa <alerts@example.com>",  # a deployment with email set up
    )
    base.update(kw)
    return Settings(_env_file=None, **base)


def reached(**kw) -> Probes:
    base = dict(
        postgres=Probe.ok(HEAD), vector_width=Probe.ok(256), stale_documents=Probe.ok(0), redis=Probe.ok({}),
        rabbitmq=Probe.ok(True), timescale=Probe.ok(True), ocr=Probe.ok(""),
    )
    base.update(kw)
    return Probes(**base)


def installed(spec) -> bool:
    return True


def by_id(checks, check_id: str) -> Check:
    return next(c for c in checks if c.id == check_id)


def status_of(checks, check_id: str) -> Status:
    return by_id(checks, check_id).status


VERIFIED = [TariffInfo("a@1", True)]


def everything(a=None, c=None, probes=None, *, head=HEAD, tariffs=VERIFIED):
    return run_checks(a or ai(), c or core(), probes or reached(), alembic_head=head, tariffs=tariffs, installed=installed)


# ------------------------------------------------------------------------------------------------ the happy path


def test_a_fully_configured_deployment_passes_every_check_that_can_pass():
    checks = everything(ai(AI_EMBEDDING_PROVIDER="openrouter", AI_EMBEDDING_MODEL="e", AI_EMBEDDING_DIMENSIONS=1536), probes=reached(vector_width=Probe.ok(1536)))
    bad = [(c.id, c.status.value, c.detail) for c in checks if c.status is not Status.PASS]
    # The environment is not production, so exactly that one warning remains.
    assert [b[0] for b in bad] == ["environment"], bad
    assert exit_code(checks) == 0


# ------------------------------------------------------------------------------------------------------ models


def test_a_missing_answer_key_is_a_failure_and_names_the_setting_not_a_value():
    checks = check_models(ai(OPENROUTER_API_KEY=None), installed=installed)
    answer = by_id(checks, "llm.answer")
    assert answer.status is Status.FAIL and "OPENROUTER_API_KEY is not set" in answer.detail


@pytest.mark.parametrize(
    ("provider", "key_setting"),
    [("anthropic", "ANTHROPIC_API_KEY"), ("openai", "OPENAI_API_KEY"), ("google_genai", "GOOGLE_API_KEY"), ("groq", "GROQ_API_KEY"), ("openrouter", "OPENROUTER_API_KEY")],
)
def test_each_provider_needs_its_own_key(provider, key_setting):
    base = dict(AI_LLM_PROVIDER=provider, AI_LLM_MODEL="m", AI_JUDGE_LLM_PROVIDER=provider, OPENROUTER_API_KEY=None)
    assert status_of(check_models(ai(**base), installed=installed), "llm.answer") is Status.FAIL
    assert status_of(check_models(ai(**{**base, key_setting: SecretStr("k")}), installed=installed), "llm.answer") is Status.PASS


def test_ollama_needs_no_key_and_an_unknown_provider_fails():
    assert status_of(check_models(ai(AI_LLM_PROVIDER="ollama", OPENROUTER_API_KEY=None, AI_JUDGE_LLM_PROVIDER="ollama"), installed=installed), "llm.answer") is Status.PASS
    unknown = by_id(check_models(ai(AI_LLM_PROVIDER="skynet"), installed=installed), "llm.answer")
    assert unknown.status is Status.FAIL and "unknown provider" in unknown.detail


def test_a_provider_package_that_is_not_installed_fails_with_the_command_to_fix_it():
    answer = by_id(check_models(ai(), installed=lambda spec: False), "llm.answer")
    assert answer.status is Status.FAIL and answer.fix.startswith("pip install ")


def test_no_model_at_all_fails():
    assert status_of(check_models(ai(AI_LLM_MODEL=""), installed=installed), "llm.answer") is Status.FAIL


def test_the_router_may_fall_back_to_the_answer_model_and_says_so():
    router = by_id(check_models(ai(), installed=installed), "llm.router")
    assert router.status is Status.PASS and "the answer model routes" in router.detail
    own = by_id(check_models(ai(AI_ROUTER_LLM_MODEL="small-router"), installed=installed), "llm.router")
    assert "small-router" in own.detail and "routes" not in own.detail


def test_the_guard_classifier_is_only_checked_when_it_is_switched_on():
    off = by_id(check_models(ai(AI_GUARD_CLASSIFIER_ENABLED=False), installed=installed), "llm.guard")
    assert off.status is Status.PASS and "classifier off" in off.detail
    on_without_key = check_models(ai(AI_GUARD_CLASSIFIER_ENABLED=True, AI_GUARD_LLM_PROVIDER="anthropic", AI_GUARD_LLM_MODEL="g"), installed=installed)
    assert status_of(on_without_key, "llm.guard") is Status.FAIL, "a guard model on a provider whose key is missing"


def test_the_judge_must_be_set_and_must_differ_from_the_answer_model():
    unset = by_id(check_models(ai(AI_JUDGE_LLM_MODEL=""), installed=installed), "llm.judge")
    assert unset.status is Status.FAIL and "would be the answer model" in unset.detail
    same = by_id(check_models(ai(AI_JUDGE_LLM_MODEL="answer-model"), installed=installed), "llm.judge")
    assert same.status is Status.FAIL and "stronger" in same.fix
    same_other_case = by_id(check_models(ai(AI_JUDGE_LLM_PROVIDER="OpenRouter", AI_JUDGE_LLM_MODEL="answer-model"), installed=installed), "llm.judge")
    assert same_other_case.status is Status.FAIL, "the provider name's case does not make it a different model"
    different = by_id(check_models(ai(), installed=installed), "llm.judge")
    assert different.status is Status.PASS and "STRONGER one is for you to check" in different.detail


def test_a_judge_on_a_provider_without_a_key_fails():
    judge = by_id(check_models(ai(AI_JUDGE_LLM_PROVIDER="anthropic", AI_JUDGE_LLM_MODEL="big"), installed=installed), "llm.judge")
    assert judge.status is Status.FAIL and "ANTHROPIC_API_KEY" in judge.detail


def test_with_ai_switched_off_nothing_else_about_models_matters():
    checks = check_models(ai(AI_ENABLED=False), installed=installed)
    assert [(c.id, c.status) for c in checks] == [("llm.enabled", Status.FAIL)]


# --------------------------------------------------------------------------------------------------- embeddings


def test_the_hashing_embedder_warns_and_a_real_one_needs_its_key():
    assert status_of(check_embedding(ai(), reached(), installed=installed), "embedding.model") is Status.WARN
    real = ai(AI_EMBEDDING_PROVIDER="openai", AI_EMBEDDING_MODEL="text-embedding-3-small", AI_EMBEDDING_DIMENSIONS=1536)
    assert status_of(check_embedding(real, reached(vector_width=Probe.ok(1536)), installed=installed), "embedding.model") is Status.FAIL
    keyed = ai(AI_EMBEDDING_PROVIDER="openai", AI_EMBEDDING_MODEL="x", AI_EMBEDDING_DIMENSIONS=1536, OPENAI_API_KEY=SecretStr("k"))
    assert status_of(check_embedding(keyed, reached(vector_width=Probe.ok(1536)), installed=installed), "embedding.model") is Status.PASS


def test_a_stored_vector_width_that_differs_from_the_embedder_fails_and_names_the_command():
    check = by_id(check_embedding(ai(AI_EMBEDDING_DIMENSIONS=1536), reached(vector_width=Probe.ok(256)), installed=installed), "embedding.reembed")
    assert check.status is Status.FAIL and "256" in check.detail and "1536" in check.detail and "--resize-vector" in check.fix


def test_documents_embedded_with_another_model_ask_for_a_reembed():
    check = by_id(check_embedding(ai(), reached(stale_documents=Probe.ok(3)), installed=installed), "embedding.reembed")
    assert check.status is Status.WARN and "3 document" in check.detail and check.fix.endswith("knowledge.reembed")
    assert status_of(check_embedding(ai(), reached(stale_documents=Probe.ok(0)), installed=installed), "embedding.reembed") is Status.PASS


def test_without_a_database_the_vector_width_is_a_warning_not_a_guess():
    for probes, words in ((Probes(), "--offline"), (reached(vector_width=Probe.unreachable("OSError")), "OSError")):
        check = by_id(check_embedding(ai(), probes, installed=installed), "embedding.reembed")
        assert check.status is Status.WARN and words in check.detail


def test_a_missing_vector_column_is_a_warning():
    assert status_of(check_embedding(ai(), reached(vector_width=Probe.ok(None)), installed=installed), "embedding.reembed") is Status.WARN


# -------------------------------------------------------------------------------------- platform and environment


def test_the_memory_stores_warn_in_development_and_fail_in_production():
    memory = ai(AI_PLATFORM_STORE="memory", AI_PII_VAULT_BACKEND="memory", AI_CHECKPOINT_BACKEND="memory")
    dev = check_platform(memory, core())
    assert [(c.id, c.status) for c in dev] == [("platform.store", Status.WARN), ("platform.vault", Status.PASS), ("platform.checkpoint", Status.WARN)]
    prod = check_platform(memory, core(ENVIRONMENT="production"))
    assert [c.status for c in prod] == [Status.FAIL, Status.WARN, Status.FAIL]
    assert all(c.status is Status.PASS for c in check_platform(ai(), core(ENVIRONMENT="production")))


def test_the_redis_vault_needs_its_key():
    check = by_id(check_platform(ai(AI_PII_VAULT_KEY=None), core()), "platform.vault")
    assert check.status is Status.FAIL and "AI_PII_VAULT_KEY" in check.detail


def test_production_with_the_shipped_secrets_fails():
    bad = check_environment(core(ENVIRONMENT="production", JWT_SECRET_KEY="change-this-secret-in-env", INGEST_TOKEN="dev-ingest-token", DEBUG=True))
    assert bad.status is Status.FAIL and "JWT_SECRET_KEY" in bad.detail and "INGEST_TOKEN" in bad.detail and "DEBUG" in bad.detail
    good = check_environment(core(ENVIRONMENT="Production", JWT_SECRET_KEY="x" * 40, INGEST_TOKEN="y" * 30, DEBUG=False))
    assert good.status is Status.PASS
    assert check_environment(core(ENVIRONMENT="staging")).status is Status.WARN


# ------------------------------------------------------------------------------------------------ infrastructure


def test_migrations_at_head_pass_behind_head_fail_unreachable_warns():
    assert check_migrations(reached(), HEAD).status is Status.PASS
    behind = check_migrations(reached(postgres=Probe.ok("202611140004")), HEAD)
    assert behind.status is Status.FAIL and "202611140004" in behind.detail and behind.fix == "alembic upgrade head"
    fresh = check_migrations(reached(postgres=Probe.ok("")), HEAD)
    assert fresh.status is Status.FAIL and "no revision" in fresh.detail
    assert check_migrations(Probes(), HEAD).status is Status.WARN
    assert check_migrations(reached(postgres=Probe.unreachable("OSError")), HEAD).status is Status.WARN
    assert check_migrations(reached(), None).status is Status.WARN


def test_each_service_that_cannot_be_reached_fails_unless_it_is_not_needed():
    down = Probes(
        postgres=Probe.unreachable("ConnectionRefusedError"), redis=Probe.unreachable("ConnectionError"),
        rabbitmq=Probe.unreachable("AMQPConnectionError"), timescale=Probe.unreachable("OSError"),
    )
    checks = {c.id: c for c in check_infrastructure(ai(), core(), down)}
    assert {k: v.status for k, v in checks.items()} == {
        "infra.postgres": Status.FAIL, "infra.redis": Status.FAIL, "infra.rabbitmq": Status.FAIL, "infra.timescale": Status.FAIL,
    }
    no_redis_needed = {c.id: c for c in check_infrastructure(ai(AI_PLATFORM_STORE="memory", AI_PII_VAULT_BACKEND="memory"), core(), down)}
    assert no_redis_needed["infra.redis"].status is Status.WARN and "not required" in no_redis_needed["infra.redis"].detail
    assert all(c.status is Status.PASS for c in check_infrastructure(ai(), core(), reached()))


def test_offline_marks_every_service_as_not_checked():
    assert all(c.status is Status.WARN and "--offline" in c.detail for c in check_infrastructure(ai(), core(), Probes()))


# --------------------------------------------------------------------------------------------------- behaviour


def test_prompt_versions_are_the_registry_defaults_unless_overridden_and_a_typo_fails():
    assert check_prompts(ai()).status is Status.PASS
    assert check_prompts(ai(AI_PROMPT_ANSWER_VERSION="nope")).status is Status.FAIL
    from app.agents_platform.registry import prompts

    other = next(v for v in prompts.versions(prompts.ANSWER) if v != prompts.default_version(prompts.ANSWER))
    overridden = check_prompts(ai(AI_PROMPT_ANSWER_VERSION=other))
    assert overridden.status is Status.WARN and "overridden" in overridden.detail
    canary = check_prompts(ai(AI_CANARY_PROMPT_VERSION=other, AI_CANARY_FRACTION=0.1))
    assert canary.status is Status.WARN and "canary" in canary.detail


def test_budgets_disabled_or_unreserved_warn_and_the_numbers_are_shown():
    ok = check_budgets(ai())  # plan tiers off by default: one budget for everyone, no plus limit shown
    assert ok.status is Status.PASS and "30,000" in ok.detail and "200,000" not in ok.detail
    tiered = check_budgets(ai(PLAN_TIERS_ENABLED=True))
    assert "30,000" in tiered.detail and "200,000" in tiered.detail
    assert check_budgets(ai(AI_BUDGET_ENABLED=False)).status is Status.WARN
    assert check_budgets(ai(AI_BUDGET_RESERVE_TOKENS=0)).status is Status.WARN


@pytest.mark.parametrize(
    ("mode", "status"), [("enforce", Status.PASS), ("observe", Status.WARN), ("off", Status.FAIL)],
)
def test_grounding_mode_enforce_is_recommended_observe_warns_off_fails(mode, status):
    checks = {c.id: c for c in check_guards(ai(AI_GROUNDING_MODE=mode))}
    assert checks["guard.grounding"].status is status
    assert checks["guard.output"].status is Status.PASS, "the other modes are judged on their own"


def test_every_guard_is_judged_separately():
    checks = {c.id: c.status for c in check_guards(ai(AI_OUTPUT_POLICY_MODE="off", AI_GUARD_MODE="observe", AI_PII_MODE="off"))}
    assert checks == {"guard.grounding": Status.PASS, "guard.output": Status.FAIL, "guard.input": Status.WARN, "guard.pii": Status.FAIL}


def test_switching_the_model_off_with_a_flag_fails_and_other_flags_warn():
    assert status_of(check_kill_switches(ai(AI_FLAGS_DISABLED="ai.llm.enabled"), core(), reached()), "switches.flags") is Status.FAIL
    warn = by_id(check_kill_switches(ai(AI_FLAGS_DISABLED="ai.agent.knowledge.enabled"), core(), reached()), "switches.flags")
    assert warn.status is Status.WARN and "ai.agent.knowledge.enabled" in warn.detail
    assert status_of(check_kill_switches(ai(), core(), reached()), "switches.flags") is Status.PASS


def test_a_runtime_override_in_redis_counts_in_both_directions():
    off_at_runtime = check_kill_switches(ai(), core(), reached(redis=Probe.ok({"ai.llm.enabled": False})))
    assert status_of(off_at_runtime, "switches.flags") is Status.FAIL
    back_on = check_kill_switches(ai(AI_FLAGS_DISABLED="ai.llm.enabled"), core(), reached(redis=Probe.ok({"ai.llm.enabled": True})))
    assert status_of(back_on, "switches.flags") is Status.PASS, "an override wins over the environment, as it does at runtime"
    assert "not read" in by_id(check_kill_switches(ai(), core(), Probes()), "switches.flags").detail


def test_an_unknown_flag_name_fails_instead_of_being_ignored():
    check = by_id(check_kill_switches(ai(AI_FLAGS_DISABLED="ai.llm.enabeld"), core(), reached()), "switches.flags")
    assert check.status is Status.FAIL and "unknown feature flag" in check.detail


def test_the_device_kill_switch_state_is_reported():
    assert status_of(check_kill_switches(ai(), core(DEVICE_KILL_SWITCH=True), reached()), "switches.device") is Status.WARN
    assert status_of(check_kill_switches(ai(), core(DEVICE_CONTROL_ENABLED=False), reached()), "switches.device") is Status.WARN
    assert status_of(check_kill_switches(ai(), core(), reached()), "switches.device") is Status.PASS


def test_the_call_caps_are_listed_and_a_zero_cap_on_an_enabled_source_warns():
    quiet = check_call_caps(ai())
    assert quiet.status is Status.PASS and "--max-calls" in quiet.detail and "retried up to 2" in quiet.detail
    on = check_call_caps(ai(AI_JUDGE_SAMPLE_RATE=0.1, AI_JUDGE_SAMPLE_MAX_CALLS_PER_DAY=50, AI_JUDGE_SAMPLE_MAX_CALLS_PER_RUN=20, AI_AMBIENT_LLM_ENABLED=True))
    assert on.status is Status.PASS and "50/day" in on.detail and "200 calls per run" in on.detail
    zero = check_call_caps(ai(AI_JUDGE_SAMPLE_RATE=0.1, AI_JUDGE_SAMPLE_MAX_CALLS_PER_DAY=0))
    assert zero.status is Status.WARN and "scores nothing" in zero.detail


def test_illustrative_tariffs_warn_and_verified_ones_pass():
    mixed = check_tariffs([TariffInfo("a@1", True), TariffInfo("b@1", False), TariffInfo("c@1", False)])
    assert mixed.status is Status.WARN and "2 of 3" in mixed.detail and "Y11" in mixed.fix
    assert check_tariffs([TariffInfo("a@1", True)]).status is Status.PASS
    assert check_tariffs([]).status is Status.WARN


def test_push_is_off_by_default_and_a_bad_webhook_is_a_warning():
    assert check_push(ai()).status is Status.PASS
    assert check_push(ai(AI_PUSH_WEBHOOK_URL="http://x.example.com", AI_PUSH_WEBHOOK_SECRET=SecretStr("s"))).status is Status.WARN
    on = check_push(ai(AI_PUSH_WEBHOOK_URL="https://push.example.com/hook", AI_PUSH_WEBHOOK_SECRET=SecretStr("s")))
    assert on.status is Status.PASS and "push.example.com" in on.detail


# --------------------------------------------------------------------------------------------- the exit code


def test_any_failure_exits_non_zero_and_warnings_alone_do_not():
    assert exit_code([Check("a", "A", Status.PASS, ""), Check("b", "B", Status.WARN, "")]) == 0
    assert exit_code([Check("a", "A", Status.PASS, ""), Check("b", "B", Status.FAIL, "")]) == 1
    assert exit_code([]) == 0


def test_the_whole_run_exits_non_zero_for_a_single_real_failure_and_zero_without():
    assert exit_code(everything()) == 0
    assert exit_code(everything(ai(AI_JUDGE_LLM_MODEL=""))) == 1
    assert exit_code(everything(ai(AI_GROUNDING_MODE="off"))) == 1
    assert exit_code(everything(probes=reached(rabbitmq=Probe.unreachable("OSError")))) == 1
    assert exit_code(everything(probes=reached(postgres=Probe.ok("old")))) == 1


# ---------------------------------------------------------------------------------------------- no secret leaks

CANARIES = ["sk-or-ANSWERKEY1234", "VAULTKEYVAULTKEYVAULTKEY", "PUSHSECRET-do-not-print", "dbpassword-do-not-print", "rabbitpass-do-not-print", "tspass-do-not-print", "redispass-do-not-print", "ANTHROPICKEY-do-not-print", "JWTSECRET-do-not-print"]


def leaky_settings():
    a = ai(
        ANTHROPIC_API_KEY=SecretStr("ANTHROPICKEY-do-not-print"), AI_PUSH_WEBHOOK_URL="https://push.example.com/hook?token=PUSHSECRET-do-not-print",
        AI_PUSH_WEBHOOK_SECRET=SecretStr("PUSHSECRET-do-not-print"), AI_REDIS_URL="redis://:redispass-do-not-print@redis.internal:6380/3",
    )
    c = core(
        DATABASE_URL="postgresql+asyncpg://admin:dbpassword-do-not-print@db.internal:5432/volta", RABBITMQ_URL="amqp://u:rabbitpass-do-not-print@mq.internal:5672/volta",
        TIMESCALE_DATABASE_URL="postgresql+asyncpg://u:tspass-do-not-print@ts.internal:5433/ts", JWT_SECRET_KEY="JWTSECRET-do-not-print",
    )
    return a, c


def test_no_secret_and_no_credential_appears_in_the_text_or_json_output():
    a, c = leaky_settings()
    checks = everything(a, c, probes=reached(postgres=Probe.unreachable("OSError"), rabbitmq=Probe.unreachable("AMQPConnectionError")))
    for output in (render_text(checks), render_json(checks)):
        for canary in CANARIES:
            assert canary not in output, canary
    text = render_text(checks)
    assert "db.internal:5432/volta" in text and "mq.internal:5672/volta" in text, "host, port and database are shown, nothing else"
    assert "admin" not in text.split("db.internal")[0].split()[-1], "and not the user"


def test_a_key_is_reported_as_set_or_unset_and_nothing_more():
    assert secret_state(SecretStr("abcdef1234567890")) == "set" and secret_state(SecretStr("  ")) == "unset" and secret_state(None) == "unset"
    assert "7890" not in render_text(check_models(ai(OPENROUTER_API_KEY=SecretStr("abcdef1234567890")), installed=installed))


def test_a_connection_url_is_reduced_to_host_port_and_database():
    assert safe_endpoint("postgresql+asyncpg://admin:s3cret@db.internal:5432/volta?ssl=require") == "db.internal:5432/volta"
    assert safe_endpoint("redis://:pw@cache:6379/2") == "cache:6379/2"
    assert safe_endpoint("amqp://u:p@mq/vhost") == "mq/vhost"
    assert safe_endpoint("not a url at all ::: s3cret") == "(not a valid URL)"


# ---------------------------------------------------------------------------------------------------- the probes


async def test_a_probe_that_fails_returns_the_class_name_and_never_the_message():
    async def boom():
        raise ConnectionRefusedError("could not connect to amqp://user:SECRETPASS@host")

    result = await probe_module._guarded(boom, 1.0)
    assert result.reached is False and result.error == "ConnectionRefusedError" and "SECRETPASS" not in repr(result)


async def test_a_probe_that_hangs_is_cut_off_at_the_timeout():
    async def hang():
        await asyncio.sleep(10)

    result = await probe_module._guarded(hang, 0.05)
    assert result.reached is False and result.error == "TimeoutError"


def test_the_alembic_head_is_the_one_in_the_scripts():
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    config = Config(str(probe_module.BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(probe_module.BACKEND_ROOT / "alembic"))
    heads = ScriptDirectory.from_config(config).get_heads()
    assert len(heads) == 1 and probe_module.alembic_head() == heads[0]


def test_the_shipped_tariff_tables_are_read_with_their_verified_flag():
    from app.agents_platform.agents.bill_tariff.tables import default_registry

    infos = probe_module.tariff_infos()
    assert len(infos) == len(default_registry().tables) and all(isinstance(i.verified, bool) for i in infos)


# ----------------------------------------------------------------------------------------------- the ping


class FakeLLM:
    def __init__(self, *, available=True, fail: Exception | None = None):
        self.available, self.fail, self.calls = available, fail, []

    def is_available(self, role) -> bool:
        return self.available

    async def ainvoke(self, role, schema, messages, *, config=None):
        self.calls.append((role, schema, [m.content for m in messages]))
        if self.fail is not None:
            raise self.fail
        return StructuredResult(output=schema(ok=True), model="m", usage=TokenUsage(7, 2, 9), latency_ms=123)


async def test_the_ping_makes_exactly_one_call_and_counts_it():
    llm, budget, seen = FakeLLM(), ModelCallBudget(1), []

    def build(settings):
        seen.append(settings)
        return llm

    check = await ping_model(ai(AI_LLM_MAX_RETRIES=5, AI_FALLBACK_LLM_MODEL="x"), budget, build=build)

    assert check.status is Status.PASS and len(llm.calls) == 1 and budget.used == 1
    assert "123 ms" in check.detail and "1 call spent" in check.detail
    assert llm.calls[0][0] is LLMRole.ANSWER
    s = seen[0]
    assert (s.AI_LLM_MAX_RETRIES, s.AI_FALLBACK_LLM_MODEL, s.AI_LLM_MAX_OUTPUT_TOKENS) == (0, "", PING_MAX_OUTPUT_TOKENS), "one counted call is one request"


async def test_the_ping_refuses_when_the_budget_does_not_allow_it():
    llm = FakeLLM()
    check = await ping_model(ai(), ModelCallBudget(0), build=lambda s: llm)
    assert check.status is Status.FAIL and llm.calls == [] and "nothing was sent" in check.detail


async def test_the_ping_sends_nothing_when_the_client_is_not_available():
    llm, budget = FakeLLM(available=False), ModelCallBudget(1)
    check = await ping_model(ai(), budget, build=lambda s: llm)
    assert check.status is Status.FAIL and llm.calls == [] and budget.used == 0


async def test_a_failed_ping_is_still_counted_and_reports_the_class_not_the_message():
    llm, budget = FakeLLM(fail=RuntimeError("401 invalid key sk-or-ANSWERKEY1234")), ModelCallBudget(1)
    check = await ping_model(ai(), budget, build=lambda s: llm)
    assert check.status is Status.FAIL and budget.used == 1 and "RuntimeError" in check.detail and "sk-or" not in check.detail


def test_ping_settings_leave_the_rest_of_the_configuration_alone():
    base = ai(AI_LLM_MODEL="keep-me", AI_LLM_MAX_RETRIES=4)
    changed = ping_settings(base)
    assert changed.AI_LLM_MODEL == "keep-me" and changed.AI_LLM_MAX_RETRIES == 0
    assert base.AI_LLM_MAX_RETRIES == 4, "the caller's settings are not modified"


# ------------------------------------------------------------------------------------------- the command line


def parse(argv):
    parser = cli.build_parser()
    args = parser.parse_args(argv)
    cli.validate(args, parser)
    return args


@pytest.mark.parametrize(
    "argv",
    [["--ping"], ["--ping", "--max-calls", "2"], ["--ping", "--max-calls", "0"], ["--max-calls", "1"], ["--max-calls", "3"]],
)
def test_the_ping_is_refused_without_an_explicit_cap_of_exactly_one(argv, capsys):
    with pytest.raises(SystemExit) as stop:
        parse(argv)
    assert stop.value.code == 2 and "max-calls" in capsys.readouterr().err


def test_the_accepted_forms():
    assert parse([]).ping is False
    assert parse(["--offline", "--json"]).offline is True
    assert parse(["--ping", "--max-calls", "1"]).ping is True


async def fake_probes(ai_, core_, *, timeout):
    return reached()


async def run_cli(argv, **overrides):
    args = parse(argv)
    defaults = dict(ai=ai(), core=core(), run_probes=fake_probes, alembic_head=lambda: HEAD, tariffs=lambda: VERIFIED)
    defaults.update(overrides)
    return await cli.run(args, **defaults)


async def test_without_ping_no_model_call_is_made_or_even_possible():
    async def exploding_ping(*a, **k):
        raise AssertionError("a ping was attempted without --ping")

    checks, calls = await run_cli([], ping=exploding_ping)
    assert calls == 0 and not any(c.id == "ping" for c in checks)


async def test_offline_runs_no_probe_at_all():
    async def exploding_probes(*a, **k):
        raise AssertionError("a probe ran with --offline")

    checks, _ = await run_cli(["--offline"], run_probes=exploding_probes)
    assert all("--offline" in c.detail for c in checks if c.id.startswith("infra."))


async def test_ping_with_the_cap_makes_one_call_through_the_budget():
    received = {}

    async def ping(ai_, budget):
        received["max"] = budget.maximum
        budget.charge(1)
        return Check("ping", "Real-model ping", Status.PASS, "ok")

    checks, calls = await run_cli(["--ping", "--max-calls", "1"], ping=ping)
    assert calls == 1 and received["max"] == 1 and by_id(checks, "ping").status is Status.PASS


async def test_the_ping_is_skipped_when_the_answer_model_is_unusable():
    async def ping(*a, **k):
        raise AssertionError("pinged an unusable model")

    checks, calls = await run_cli(["--ping", "--max-calls", "1"], ai=ai(OPENROUTER_API_KEY=None), ping=ping)
    assert calls == 0 and by_id(checks, "ping").status is Status.FAIL and "no call was made" in by_id(checks, "ping").detail


def test_main_prints_the_checklist_and_returns_the_exit_code(capsys, monkeypatch):
    monkeypatch.setattr(cli, "get_ai_settings", lambda: ai())
    monkeypatch.setattr(cli, "core_settings", core())
    monkeypatch.setattr(probe_module, "alembic_head", lambda: HEAD)
    monkeypatch.setattr(probe_module, "tariff_infos", lambda: VERIFIED)
    code = cli.main(["--offline"], alembic_head=lambda: HEAD, tariffs=lambda: VERIFIED)
    out = capsys.readouterr().out
    assert code == 0 and "[PASS] Answer model" in out and "Model calls made: 0" in out and out.rstrip().endswith("(read the WARN lines)")

    code = cli.main(["--offline", "--json"], ai=ai(AI_JUDGE_LLM_MODEL=""), alembic_head=lambda: HEAD, tariffs=lambda: VERIFIED)
    payload = json.loads(capsys.readouterr().out)
    assert code == 1 and payload["ready"] is False and payload["summary"]["FAIL"] >= 1 and payload["model_calls"] == 0


def test_the_text_shows_the_fix_for_everything_that_is_not_a_pass():
    text = render_text([Check("a", "A", Status.PASS, "fine", "never shown"), Check("b", "B", Status.WARN, "hmm", "do this")])
    assert "never shown" not in text and "-> do this" in text and "Result: ready" in text
    assert "NOT READY" in render_text([Check("b", "B", Status.FAIL, "bad", "fix it")])
