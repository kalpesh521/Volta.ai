"""
The Phase 2 services of one deployment, built once at startup from settings.

Building them eagerly is the point: a malformed flag name, an unknown prompt version or a missing vault key stops
the process at boot with a clear message, instead of failing the first request that happens to touch it.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

from app.agents_platform.budgets.service import TokenBudget
from app.agents_platform.cache import SemanticCache, build_semantic_cache
from app.agents_platform.budgets.store import BudgetStore, InMemoryBudgetStore, RedisBudgetStore
from app.agents_platform.guardrails.abuse import AbuseGuard, AbuseStore, InMemoryAbuseStore, RedisAbuseStore
from app.agents_platform.guardrails.input_guard import InputGuard
from app.agents_platform.guardrails.pii.vault import InMemoryVault, RedisVault, Vault, parse_key
from app.agents_platform.infra.redis import RedisProvider, get_redis_provider
from app.agents_platform.locks import ConversationLock, InMemoryConversationLock, RedisConversationLock
from app.agents_platform.model_routing import build_router
from app.agents_platform.online.pricing import publish_prices
from app.agents_platform.online.queue import InMemorySampleQueue, RedisSampleQueue, SampleQueue
from app.agents_platform.online.sampler import JudgeSampler
from app.agents_platform.registry.entitlements import EntitlementRules
from app.agents_platform.registry.flags import (
    FeatureFlags,
    FlagStore,
    InMemoryFlagStore,
    RedisFlagStore,
    parse_disabled,
)
from app.agents_platform.registry.prompts import ResolvedPrompts, resolve_prompts
from app.ai.config import AISettings
from app.ai.llm.routed import ModelRouter

logger = logging.getLogger("volta.agents.platform")


@dataclass(frozen=True)
class Platform:
    settings: AISettings
    guard: InputGuard
    vault: Vault
    abuse: AbuseGuard
    budget: TokenBudget
    flags: FeatureFlags
    prompts: ResolvedPrompts
    locks: ConversationLock
    entitlements: EntitlementRules
    # Online judge sampling (tracker 5.4a). None unless AI_JUDGE_SAMPLE_RATE > 0.
    judge_sampler: JudgeSampler | None = None
    # Semantic answer cache for knowledge questions (docs/multi-agent/21). None unless AI_SEMANTIC_CACHE_ENABLED.
    semantic_cache: SemanticCache | None = None
    # Model routing (doc 20). None while AI_ROUTING_TIERS is empty: every call uses its role's model.
    router: ModelRouter | None = None


def _vault(settings: AISettings, provider: RedisProvider) -> Vault:
    if settings.AI_PII_VAULT_BACKEND == "memory":
        return InMemoryVault(ttl_seconds=settings.AI_PII_VAULT_TTL_SECONDS)
    if settings.AI_PII_VAULT_KEY is None:
        raise ValueError(
            "AI_PII_VAULT_KEY is required when AI_PII_VAULT_BACKEND=redis (urlsafe base64 of 32 bytes). Generate one: "
            "python -c \"from app.agents_platform.guardrails.pii.vault import generate_key; print(generate_key())\""
        )
    return RedisVault(
        provider, key=parse_key(settings.AI_PII_VAULT_KEY.get_secret_value()), ttl_seconds=settings.AI_PII_VAULT_TTL_SECONDS
    )


def build_platform(settings: AISettings, provider: RedisProvider | None = None) -> Platform:
    shared = settings.AI_PLATFORM_STORE == "redis"
    provider = provider or get_redis_provider()

    budget_store: BudgetStore = RedisBudgetStore(provider) if shared else InMemoryBudgetStore()
    abuse_store: AbuseStore = RedisAbuseStore(provider) if shared else InMemoryAbuseStore()
    flag_store: FlagStore = RedisFlagStore(provider) if shared else InMemoryFlagStore()
    publish_prices(settings)  # validates AI_LLM_PRICES_USD_PER_MILLION: a typo stops startup

    return Platform(
        settings=settings,
        guard=InputGuard(settings),
        vault=_vault(settings, provider),
        abuse=AbuseGuard(
            abuse_store,
            strike_limit=settings.AI_GUARD_STRIKE_LIMIT,
            window_seconds=settings.AI_GUARD_STRIKE_WINDOW_SECONDS,
            base_cooldown_seconds=settings.AI_GUARD_COOLDOWN_BASE_SECONDS,
            max_cooldown_seconds=settings.AI_GUARD_COOLDOWN_MAX_SECONDS,
        ),
        budget=TokenBudget(budget_store, settings),
        flags=FeatureFlags(flag_store, baseline_disabled=parse_disabled(settings.AI_FLAGS_DISABLED)),
        prompts=resolve_prompts(settings),
        locks=RedisConversationLock(provider) if shared else InMemoryConversationLock(),
        entitlements=EntitlementRules.from_settings(settings),  # a typo in the agent list stops startup
        judge_sampler=_judge_sampler(settings, provider, shared),
        semantic_cache=build_semantic_cache(settings, provider),
        router=build_router(settings),  # a bad tier, plan or provider stops startup
    )


def _judge_sampler(settings: AISettings, provider: RedisProvider, shared: bool) -> JudgeSampler | None:
    if settings.AI_JUDGE_SAMPLE_RATE <= 0:
        return None
    queue: SampleQueue = (
        RedisSampleQueue(provider, settings.AI_JUDGE_SAMPLE_QUEUE_MAX)
        if shared
        else InMemorySampleQueue(settings.AI_JUDGE_SAMPLE_QUEUE_MAX)
    )
    if not shared:
        logger.warning(
            "AI_JUDGE_SAMPLE_RATE=%s with AI_PLATFORM_STORE=memory: samples are queued in this process only, "
            "so the judge worker (a separate process) will never see them. Use AI_PLATFORM_STORE=redis.",
            settings.AI_JUDGE_SAMPLE_RATE,
        )
    return JudgeSampler(queue, settings)
