"""
Plan tiers. The tier is stored on the user (`users.plan_tier`); the limits live in settings.

Tiers are switched off by default (`PLAN_TIERS_ENABLED`, tracker Y-07): then `user_tier` gives every user the same tier
(`free`, so the one budget everyone shares is the conservative `_FREE` limits) and `EntitlementRules` restricts nothing,
so no feature differs between users. The stored column is kept untouched for when tiers are switched back on.
"""
from __future__ import annotations

from enum import StrEnum

from app.ai.config import AISettings


class Tier(StrEnum):
    FREE = "free"
    PLUS = "plus"

    @classmethod
    def parse(cls, value: str | None) -> Tier:
        """An unknown or missing tier is the most restricted one, never an error and never a free upgrade."""
        try:
            return cls(value) if value else cls.FREE
        except ValueError:
            return cls.FREE


def tiers_enabled(settings: AISettings) -> bool:
    return bool(getattr(settings, "PLAN_TIERS_ENABLED", False))


def user_tier(stored: str | None, settings: AISettings) -> Tier:
    """The tier a request runs under: the stored one when tiers are on, otherwise the same tier for everyone."""
    return Tier.parse(stored) if tiers_enabled(settings) else Tier.FREE


def daily_token_limit(tier: Tier, settings: AISettings) -> int:
    return {
        Tier.FREE: settings.AI_BUDGET_DAILY_TOKENS_FREE,
        Tier.PLUS: settings.AI_BUDGET_DAILY_TOKENS_PLUS,
    }[tier]


def monthly_token_limit(tier: Tier, settings: AISettings) -> int:
    """Tokens per tenant per calendar month for this tier. 0 means the monthly budget is switched off."""
    return {
        Tier.FREE: settings.AI_TENANT_MONTHLY_TOKENS_FREE,
        Tier.PLUS: settings.AI_TENANT_MONTHLY_TOKENS_PLUS,
    }[tier]
