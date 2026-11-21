"""
Semantic cache (doc 21), the pure parts and the stores: eligibility rules, the exact key, similarity, TTL and bounds,
fail-open, erasure, and the offline threshold evaluation. No graph, no HTTP, no model.

Redis-backed store tests run when TEST_REDIS_URL is set (they wipe that database), on memory always.
"""
from __future__ import annotations

import uuid

import pytest
from prometheus_client import REGISTRY

from app.agents_platform.cache import bounds_from, build_semantic_cache, cache_for_erasure
from app.agents_platform.cache.evaluate import Pair, evaluate, load_pairs, main as evaluate_main
from app.agents_platform.cache.keys import CacheScope, evidence_fingerprint, script_of
from app.agents_platform.cache.policy import (
    SkipReason,
    contrast_conflict,
    lookup_skip_reason,
    mentions_numbers,
    store_skip_reason,
)
from app.agents_platform.cache.service import SemanticCache
from app.agents_platform.cache.similarity import cosine, pack, unpack
from app.agents_platform.cache.store import (
    CacheBounds,
    CacheEntry,
    InMemorySemanticCacheStore,
    RedisSemanticCacheStore,
)
from app.agents_platform.contracts import AgentCall, AgentName, AgentResult, AgentStatus, Plan
from app.agents_platform.registry.flags import KNOWN_FLAGS, SEMANTIC_CACHE_FLAG, FlagSnapshot
from app.ai.config import AISettings
from app.modules.knowledge.embeddings import HashingEmbedder
from tests.redis_helpers import fresh_provider, needs_redis

USER = uuid.UUID("11111111-1111-4111-8111-111111111111")
OTHER = uuid.UUID("22222222-2222-4222-8222-222222222222")
ANSWER = {"observation": "o", "explanation": "e", "recommendation": "r", "estimated_impact": "i"}
FACTS = {
    "household": {"system_type": "hybrid", "solar_capacity_kwp": 5.0},
    "knowledge": {"passages": [{"document_id": "d1", "title": "Manual", "excerpt": "Clean with soft water.", "score": 0.8}]},
}


def counter(name: str, **labels) -> float:
    return REGISTRY.get_sample_value(name, labels) or 0.0


# --- policy: lookup ---------------------------------------------------------------------------------------------------


def knowledge_plan() -> Plan:
    return Plan(calls=(AgentCall(agent=AgentName.KNOWLEDGE, question="q", intents=("document",), deadline_seconds=5),))


def knowledge_result(**overrides) -> AgentResult:
    args = dict(agent=AgentName.KNOWLEDGE, status=AgentStatus.OK, facts=FACTS, live_advice=False, requires_telemetry=False)
    return AgentResult(**{**args, **overrides})


def lookup(**overrides):
    args = dict(
        question="How should I clean my solar panels?",
        guard={"decision": "allow", "untrusted": False, "pii": {}},
        plan=knowledge_plan(),
        intents=["document"],
        results=[knowledge_result()],
        facts=FACTS,
        memory_in_prompt=False,
        offered_command=None,
        attempts=0,
    )
    return lookup_skip_reason(**{**args, **overrides})


def test_a_plain_knowledge_question_is_eligible():
    assert lookup() is None


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        ({"attempts": 1}, SkipReason.REGENERATION),
        ({"guard": {"decision": "review", "untrusted": True}}, SkipReason.GUARD),
        ({"guard": {"decision": "allow", "untrusted": True}}, SkipReason.GUARD),
        ({"guard": {"decision": "block"}}, SkipReason.GUARD),
        ({"guard": None}, SkipReason.GUARD),
        ({"guard": {"decision": "allow", "pii": {"email": 1}}}, SkipReason.PERSONAL_DATA),
        ({"intents": ["document", "battery"]}, SkipReason.NOT_KNOWLEDGE_ONLY),
        ({"intents": []}, SkipReason.NOT_KNOWLEDGE_ONLY),
        ({"offered_command": "turn off the heater"}, SkipReason.COMMAND),
        ({"memory_in_prompt": True}, SkipReason.MEMORY),
        ({"results": [knowledge_result(status=AgentStatus.PARTIAL)]}, SkipReason.PARTIAL),
        ({"results": []}, SkipReason.PARTIAL),
        ({"results": [knowledge_result(live_advice=True)]}, SkipReason.LIVE_DATA),
        ({"results": [knowledge_result(requires_telemetry=True)]}, SkipReason.LIVE_DATA),
        ({"results": [knowledge_result(freshness={"data_time": "2026-11-21T10:00:00Z"})]}, SkipReason.LIVE_DATA),
        ({"facts": {**FACTS, "live_energy": {"solar_kw": 3.1}}}, SkipReason.LIVE_DATA),
        ({"facts": {**FACTS, "battery": {"soc_percent": 50}}}, SkipReason.LIVE_DATA),
        ({"facts": {**FACTS, "some_new_section": {}}}, SkipReason.LIVE_DATA),  # allow-list, not a deny-list
        ({"question": "Is a 5 kW inverter enough?"}, SkipReason.HAS_NUMBERS),
    ],
)
def test_every_lookup_rule_refuses_its_case(overrides, reason):
    assert lookup(**overrides) is reason


@pytest.mark.parametrize(
    "plan",
    [
        Plan(calls=(AgentCall(agent=AgentName.ENERGY_INSIGHT, question="q", deadline_seconds=5),)),
        Plan(
            calls=(
                AgentCall(agent=AgentName.KNOWLEDGE, question="q", deadline_seconds=5),
                AgentCall(agent=AgentName.ENERGY_INSIGHT, question="q", deadline_seconds=5),
            )
        ),
        Plan(calls=(AgentCall(agent=AgentName.DEVICE_ACTION, question="q", deadline_seconds=5),), exclusive=True),
        Plan(calls=(AgentCall(agent=AgentName.MEMORY, question="q", deadline_seconds=5),), exclusive=True),
        Plan(calls=(AgentCall(agent=AgentName.AUTOMATION_RULE, question="q", deadline_seconds=5),), exclusive=True),
        Plan(calls=(AgentCall(agent=AgentName.FORECAST, question="q", deadline_seconds=5),)),
        Plan(refusal="out_of_scope"),
        Plan(calls=(AgentCall(agent=AgentName.KNOWLEDGE, question="q", deadline_seconds=5),), exclusive=True),
    ],
    ids=["energy", "knowledge+energy", "device", "memory", "automation", "forecast", "refusal", "exclusive knowledge"],
)
def test_only_a_single_knowledge_plan_is_eligible(plan):
    assert lookup(plan=plan) is SkipReason.NOT_KNOWLEDGE_ONLY


def test_a_result_from_another_agent_is_not_eligible_even_under_a_knowledge_plan():
    other = AgentResult(agent=AgentName.ENERGY_INSIGHT, status=AgentStatus.OK, facts=FACTS, live_advice=False)
    assert lookup(results=[other]) is SkipReason.PARTIAL


# --- policy: store ----------------------------------------------------------------------------------------------------


def finished(**overrides) -> dict:
    return {
        "guard": {"decision": "allow", "untrusted": False},
        "llm_used": True,
        "fallback_reason": None,
        "output_violations": [],
        "grounding": {"checked": 0, "ungrounded": [], "mode": "enforce"},
        "offered_command": None,
        **overrides,
    }


def test_a_clean_model_answer_may_be_stored():
    assert store_skip_reason(finished(), has_candidate=True, memory_in_prompt=False) is None


@pytest.mark.parametrize(
    ("state", "kwargs", "reason"),
    [
        (finished(), {"has_candidate": False}, SkipReason.NO_CANDIDATE),
        (finished(guard={"decision": "block"}), {}, SkipReason.GUARD),
        (finished(guard={"decision": "allow", "untrusted": True}), {}, SkipReason.GUARD),
        (finished(), {"memory_in_prompt": True}, SkipReason.MEMORY),
        (finished(llm_used=False), {}, SkipReason.NOT_MODEL_WRITTEN),
        (finished(fallback_reason="deadline_partial"), {}, SkipReason.FALLBACK),
        (finished(fallback_reason="ungrounded"), {}, SkipReason.FALLBACK),
        (finished(output_violations=["claims_action"]), {}, SkipReason.OUTPUT_POLICY),
        (finished(grounding=None), {}, SkipReason.UNGROUNDED),  # grounding off: nothing checked the numbers
        (finished(grounding={"ungrounded": ["42"], "mode": "observe"}), {}, SkipReason.UNGROUNDED),
        (finished(offered_command="turn off the heater"), {}, SkipReason.COMMAND),
        (finished(), {"fallback_model": "backup-model", "answer_call_model": "openrouter/backup-model-001"}, SkipReason.FALLBACK_MODEL),
    ],
)
def test_every_store_rule_refuses_its_case(state, kwargs, reason):
    args = {"has_candidate": True, "memory_in_prompt": False, **kwargs}
    assert store_skip_reason(state, **args) is reason


# --- meaning-flipping words and numbers -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("a", "b", "conflict"),
    [
        ("Can I clean the panels while the inverter is on?", "Can I clean the panels while the inverter is off?", True),
        ("What is the minimum charge?", "What is the maximum charge?", True),
        ("Should I wash with hard water?", "Should I not wash with hard water?", True),
        ("Should I wash with hard water?", "Shouldn't I wash with hard water?", True),
        ("Can I export at night?", "Can I export during the day?", True),
        ("How do I clean my solar panels?", "How should I clean my solar panels?", False),
        ("What is net metering?", "what is net metering", False),
    ],
)
def test_contrast_words_separate_minimal_pairs(a, b, conflict):
    assert contrast_conflict(a, b) is conflict


def test_numbers_are_detected():
    assert mentions_numbers("fault code E21") and not mentions_numbers("What is net metering?")


# --- keys -------------------------------------------------------------------------------------------------------------


def fingerprint(facts=FACTS, **overrides) -> str:
    return evidence_fingerprint(
        **{"intents": ["document"], "facts": facts, "analytics": {}, "freshness": {"status": "missing"}, **overrides}
    )


def test_the_evidence_fingerprint_ignores_retrieval_scores_and_passage_order():
    two = {
        **FACTS,
        "knowledge": {
            "passages": [
                {"document_id": "d1", "excerpt": "A", "score": 0.9},
                {"document_id": "d2", "excerpt": "B", "score": 0.5},
            ]
        },
    }
    reordered = {
        **FACTS,
        "knowledge": {
            "passages": [
                {"document_id": "d2", "excerpt": "B", "score": 0.7},
                {"document_id": "d1", "excerpt": "A", "score": 0.6},
            ]
        },
    }
    assert fingerprint(two) == fingerprint(reordered)


@pytest.mark.parametrize(
    "change",
    [
        lambda f: {**f, "knowledge": {"passages": [*f["knowledge"]["passages"], {"document_id": "d9", "excerpt": "new"}]}},
        lambda f: {**f, "knowledge": {"passages": []}},  # the document was deleted
        lambda f: {**f, "knowledge": {"passages": [{**f["knowledge"]["passages"][0], "excerpt": "Edited text."}]}},
        lambda f: {**f, "knowledge": {**f["knowledge"], "bill": {"amount_inr": 900}}},
        lambda f: {**f, "household": {**f["household"], "solar_capacity_kwp": 3.0}},
    ],
    ids=["document added", "document deleted", "passage changed", "bill added", "household changed"],
)
def test_any_change_to_the_evidence_changes_the_fingerprint(change):
    assert fingerprint(change(FACTS)) != fingerprint(FACTS)


def test_intents_analytics_and_freshness_are_part_of_the_fingerprint():
    base = fingerprint()
    assert fingerprint(intents=["document", "tariff"]) != base
    assert fingerprint(analytics={"x": 1}) != base
    assert fingerprint(freshness={"status": "fresh"}) != base


def scope(**overrides) -> CacheScope:
    args = dict(user_id=USER, evidence="e", prompt_version="v6", answer_model="p:m", embedding_model="hashing-256", script="latin")
    return CacheScope(**{**args, **overrides})


@pytest.mark.parametrize("field", ["evidence", "prompt_version", "answer_model", "embedding_model", "script"])
def test_every_key_field_changes_the_scope_digest(field):
    assert scope(**{field: "other"}).digest() != scope().digest()


def test_the_script_of_a_question():
    assert script_of("What is net metering?") == "latin"
    assert script_of("नेट मीटरिंग क्या है?") == "devanagari"
    assert script_of("1234 ?") == "none"


# --- similarity -------------------------------------------------------------------------------------------------------


def test_cosine_and_vector_packing():
    assert cosine([1.0, 0.0], [1.0, 0.0]) == pytest.approx(1.0)
    assert cosine([1.0, 0.0], [0.0, 1.0]) == pytest.approx(0.0)
    assert cosine([1.0], [1.0, 0.0]) == 0.0 and cosine([0.0, 0.0], [1.0, 0.0]) == 0.0 and cosine([], []) == 0.0
    vector = [0.25, -0.5, 0.125]
    assert unpack(pack(vector)) == pytest.approx(vector)


# --- stores -----------------------------------------------------------------------------------------------------------


class Clock:
    def __init__(self) -> None:
        self.now = 1_000_000.0

    def __call__(self) -> float:
        return self.now


def entry(entry_id: str, clock: Clock, vector=(1.0, 0.0)) -> CacheEntry:
    return CacheEntry(entry_id=entry_id, question=f"q {entry_id}", answer=ANSWER, vector=tuple(vector), model="m",
                      tokens=10, created_at=clock(), last_used_at=clock())


BOUNDS = CacheBounds(ttl_seconds=100, max_entries_per_scope=2, max_scopes_per_user=2, max_users=2)


@pytest.fixture(params=["memory", pytest.param("redis", marks=needs_redis)])
def backend(request) -> str:
    return request.param


class StoreFactory:
    """Builds the store inside the test (a Redis client must live on the test's own loop)."""

    def __init__(self, backend: str) -> None:
        self.backend = backend
        self.clock = Clock()
        self._ctx = None

    async def __aenter__(self):
        if self.backend == "memory":
            return InMemorySemanticCacheStore(BOUNDS, clock=self.clock)
        self._ctx = fresh_provider()
        provider = await self._ctx.__aenter__()
        return RedisSemanticCacheStore(provider, BOUNDS, clock=self.clock)

    async def __aexit__(self, *exc):
        if self._ctx is not None:
            await self._ctx.__aexit__(*exc)


async def test_an_entry_expires_after_the_ttl(backend):
    factory = StoreFactory(backend)
    async with factory as store:
        await store.put(USER, "s", entry("a", factory.clock))
        factory.clock.now += 99
        assert [e.entry_id for e in await store.entries(USER, "s")] == ["a"]
        factory.clock.now += 1
        assert await store.entries(USER, "s") == []


async def test_a_scope_keeps_its_most_recently_used_entries(backend):
    factory = StoreFactory(backend)
    async with factory as store:
        await store.put(USER, "s", entry("a", factory.clock))
        factory.clock.now += 1
        await store.put(USER, "s", entry("b", factory.clock))
        factory.clock.now += 1
        await store.touch(USER, "s", "a")  # "a" is now more recent than "b"
        factory.clock.now += 1
        await store.put(USER, "s", entry("c", factory.clock))
        kept = {e.entry_id: e for e in await store.entries(USER, "s")}
        assert set(kept) == {"a", "c"} and kept["a"].hits == 1


async def test_a_user_keeps_their_most_recently_used_scopes(backend):
    factory = StoreFactory(backend)
    async with factory as store:
        for name in ("s1", "s2"):
            await store.put(USER, name, entry(name, factory.clock))
            factory.clock.now += 1
        await store.touch(USER, "s1", "s1")
        factory.clock.now += 1
        await store.put(USER, "s3", entry("s3", factory.clock))
        assert await store.entries(USER, "s2") == []
        assert [e.entry_id for e in await store.entries(USER, "s1")] == ["s1"]
        assert [e.entry_id for e in await store.entries(USER, "s3")] == ["s3"]


async def test_users_are_separate_partitions_and_erasure_takes_only_one_user(backend):
    factory = StoreFactory(backend)
    async with factory as store:
        await store.put(USER, "s", entry("mine", factory.clock))
        await store.put(USER, "t", entry("mine2", factory.clock))
        await store.put(OTHER, "s", entry("theirs", factory.clock))
        assert [e.entry_id for e in await store.entries(OTHER, "s")] == ["theirs"]
        assert await store.erase_user(USER) == 2
        assert await store.entries(USER, "s") == [] and await store.entries(USER, "t") == []
        assert [e.entry_id for e in await store.entries(OTHER, "s")] == ["theirs"]


async def test_the_memory_store_drops_the_least_recently_used_user():
    clock = Clock()
    store = InMemorySemanticCacheStore(BOUNDS, clock=clock)
    third = uuid.uuid4()
    await store.put(USER, "s", entry("u1", clock))
    await store.put(OTHER, "s", entry("u2", clock))
    await store.touch(USER, "s", "u1")
    await store.put(third, "s", entry("u3", clock))
    assert await store.entries(OTHER, "s") == [] and len(await store.entries(USER, "s")) == 1


@needs_redis
async def test_redis_keys_expire_with_the_ttl():
    async with fresh_provider() as provider:
        store = RedisSemanticCacheStore(provider, BOUNDS)
        await store.put(USER, "s", entry("a", Clock()))
        client = await provider.client()
        for key in (f"volta:ai:semcache:{USER}:scopes", f"volta:ai:semcache:{USER}:recency"):
            assert 0 < await client.ttl(key) <= BOUNDS.ttl_seconds


class DeadProvider:
    async def client(self):
        return None

    def mark_down(self) -> None:
        pass


async def test_an_unreachable_redis_store_reads_as_unavailable_and_refuses_erasure():
    store = RedisSemanticCacheStore(DeadProvider(), BOUNDS)  # type: ignore[arg-type]
    assert await store.entries(USER, "s") is None
    assert await store.put(USER, "s", entry("a", Clock())) is False
    with pytest.raises(ConnectionError):
        await store.erase_user(USER)  # an account deletion must not silently keep data


# --- SemanticCache: threshold, contrast, fail open --------------------------------------------------------------------


async def test_find_returns_the_most_similar_entry_at_or_above_the_threshold():
    store = InMemorySemanticCacheStore(BOUNDS)
    cache = SemanticCache(store, HashingEmbedder(), threshold=0.9)
    for text in ("What is net metering?", "How do I clean my solar panels?"):
        await cache.save(USER, "s", question=text, vector=await cache.embed(text), answer={**ANSWER, "observation": text},
                         model="m", tokens=7)
    query = "what is net metering"
    hit = await cache.find(USER, "s", await cache.embed(query), query)
    assert hit is not None and hit.entry.answer["observation"] == "What is net metering?"
    assert hit.similarity == pytest.approx(1.0)
    far = "How do I install my inverter?"
    assert await cache.find(USER, "s", await cache.embed(far), far) is None


async def test_a_similar_question_with_a_flipped_meaning_never_hits():
    cache = SemanticCache(InMemorySemanticCacheStore(BOUNDS), HashingEmbedder(), threshold=0.5)
    stored = "Can I clean the panels while the inverter is on?"
    await cache.save(USER, "s", question=stored, vector=await cache.embed(stored), answer=ANSWER, model="m", tokens=1)
    query = "Can I clean the panels while the inverter is off?"
    before = counter("volta_semantic_cache_lookups_total", outcome="miss", reason="contrast")
    assert await cache.find(USER, "s", await cache.embed(query), query) is None
    assert counter("volta_semantic_cache_lookups_total", outcome="miss", reason="contrast") == before + 1


async def test_a_question_in_a_script_the_hasher_cannot_read_has_no_vector():
    cache = SemanticCache(InMemorySemanticCacheStore(BOUNDS), HashingEmbedder(), threshold=0.9)
    assert await cache.embed("नेट मीटरिंग क्या है?") is None


class BrokenStore:
    async def entries(self, user_id, scope):
        raise RuntimeError("store down")

    async def put(self, user_id, scope, entry):
        raise RuntimeError("store down")

    async def touch(self, user_id, scope, entry_id):
        raise RuntimeError("store down")

    async def erase_user(self, user_id):
        raise RuntimeError("store down")


class BrokenEmbedder:
    model_name = "broken"
    dimensions = 4

    async def embed_query(self, text):
        raise RuntimeError("embedder down")

    async def embed_documents(self, texts):
        raise RuntimeError("embedder down")


async def test_a_broken_store_or_embedder_is_a_miss_not_an_error():
    cache = SemanticCache(BrokenStore(), HashingEmbedder(), threshold=0.9)
    vector = await cache.embed("What is net metering?")
    errors = counter("volta_semantic_cache_lookups_total", outcome="error", reason="store")
    assert await cache.find(USER, "s", vector, "What is net metering?") is None
    assert counter("volta_semantic_cache_lookups_total", outcome="error", reason="store") == errors + 1
    assert await cache.save(USER, "s", question="q", vector=vector, answer=ANSWER, model="m", tokens=1) is False
    assert await SemanticCache(InMemorySemanticCacheStore(BOUNDS), BrokenEmbedder(), threshold=0.9).embed("q") is None
    with pytest.raises(RuntimeError):
        await cache.erase_user(USER)  # erasure is the one call that must not fail silently


async def test_a_failing_touch_still_returns_the_hit():
    class TouchFails(InMemorySemanticCacheStore):
        async def touch(self, user_id, scope, entry_id):
            raise RuntimeError("down")

    cache = SemanticCache(TouchFails(BOUNDS), HashingEmbedder(), threshold=0.9)
    vector = await cache.embed("What is net metering?")
    await cache.save(USER, "s", question="What is net metering?", vector=vector, answer=ANSWER, model="m", tokens=1)
    assert await cache.find(USER, "s", vector, "What is net metering?") is not None


async def test_a_slow_store_is_abandoned_as_a_miss():
    import asyncio

    class Slow(InMemorySemanticCacheStore):
        async def entries(self, user_id, scope):
            await asyncio.sleep(1)
            return []

    cache = SemanticCache(Slow(BOUNDS), HashingEmbedder(), threshold=0.9, lookup_timeout_seconds=0.05)
    vector = await cache.embed("What is net metering?")
    assert await cache.find(USER, "s", vector, "What is net metering?") is None


# --- settings, flag, building -----------------------------------------------------------------------------------------


def settings(**overrides) -> AISettings:
    return AISettings(_env_file=None, **overrides)


def test_the_cache_is_off_by_default_and_has_a_kill_switch():
    defaults = settings()
    assert defaults.AI_SEMANTIC_CACHE_ENABLED is False
    assert build_semantic_cache(defaults, DeadProvider()) is None  # type: ignore[arg-type]
    assert SEMANTIC_CACHE_FLAG in KNOWN_FLAGS
    assert FlagSnapshot().semantic_cache_enabled and not FlagSnapshot(frozenset({SEMANTIC_CACHE_FLAG})).semantic_cache_enabled


def test_enabled_it_follows_the_platform_store():
    memory = build_semantic_cache(settings(AI_SEMANTIC_CACHE_ENABLED=True), DeadProvider())  # type: ignore[arg-type]
    redis = build_semantic_cache(
        settings(AI_SEMANTIC_CACHE_ENABLED=True, AI_PLATFORM_STORE="redis"), DeadProvider()  # type: ignore[arg-type]
    )
    assert isinstance(memory._store, InMemorySemanticCacheStore) and isinstance(redis._store, RedisSemanticCacheStore)
    assert memory.threshold == 0.9 and memory.embedding_model == "hashing-256"
    assert bounds_from(settings()) == CacheBounds(86_400, 8, 64, 10_000)


def test_erasure_reaches_redis_entries_even_when_the_cache_is_switched_off():
    assert cache_for_erasure(settings()) is None  # memory store, cache off: nothing was ever written
    assert cache_for_erasure(settings(AI_PLATFORM_STORE="redis")) is not None


# --- offline evaluation -----------------------------------------------------------------------------------------------


async def test_the_default_threshold_has_no_false_hit_on_the_labelled_pairs():
    report = await evaluate(HashingEmbedder(), settings().AI_SEMANTIC_CACHE_SIMILARITY)
    assert report.pairs == len(load_pairs()) >= 35
    assert report.false_hits == 0 and report.precision == 1.0
    assert report.true_hits >= 3  # the local hasher only matches near-identical wording: recall is measured, not promised


async def test_a_too_low_threshold_is_caught_by_the_evaluation():
    report = await evaluate(HashingEmbedder(), 0.5)
    assert report.false_hits > 0 and report.false_hit_ids


async def test_different_scopes_never_hit_even_with_identical_text():
    pairs = [Pair(id=f"s{f}", kind="different_scope", expect="miss", a="What is net metering?", b="What is net metering?", scope=f)
             for f in ("user", "evidence", "prompt", "model", "embedding")]
    report = await evaluate(HashingEmbedder(), 0.5, pairs)
    assert report.false_hits == 0 and all(s == 1.0 for s in report.similarities.values())


def test_the_evaluation_cli_exits_non_zero_on_a_false_hit(capsys):
    assert evaluate_main(["--threshold", "0.9"]) == 0
    assert evaluate_main(["--threshold", "0.5"]) == 1
    assert "FALSE HITS" in capsys.readouterr().out


# --- preflight --------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("overrides", "environment", "status", "phrase"),
    [
        ({}, "development", "pass", "off"),
        ({"AI_SEMANTIC_CACHE_ENABLED": True, "AI_GROUNDING_MODE": "off"}, "development", "warn", "nothing is ever stored"),
        ({"AI_SEMANTIC_CACHE_ENABLED": True, "AI_SEMANTIC_CACHE_SIMILARITY": 0.8}, "development", "warn", "below"),
        ({"AI_SEMANTIC_CACHE_ENABLED": True}, "production", "warn", "each API process"),
        ({"AI_SEMANTIC_CACHE_ENABLED": True}, "development", "pass", "on: threshold 0.9"),
        ({"AI_SEMANTIC_CACHE_ENABLED": True, "AI_PLATFORM_STORE": "redis"}, "production", "pass", "store redis"),
    ],
)
def test_preflight_reports_the_cache(overrides, environment, status, phrase):
    from types import SimpleNamespace

    from app.agents_platform.preflight.checks import check_semantic_cache

    check = check_semantic_cache(settings(**overrides), SimpleNamespace(ENVIRONMENT=environment))
    assert check.id == "cache.semantic" and check.status.value == status.upper() and phrase in check.detail


async def test_find_prefers_the_closest_of_several_entries_above_the_threshold():
    store = InMemorySemanticCacheStore(BOUNDS)
    cache = SemanticCache(store, HashingEmbedder(), threshold=0.5)
    for text in ("What does my inverter manual say about earthing rules", "What does my inverter manual say about earthing"):
        await cache.save(USER, "s", question=text, vector=await cache.embed(text), answer={**ANSWER, "observation": text},
                         model="m", tokens=1)
    query = "what does my inverter manual say about earthing"
    hit = await cache.find(USER, "s", await cache.embed(query), query)
    assert hit is not None and hit.entry.answer["observation"] == "What does my inverter manual say about earthing"
