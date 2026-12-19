"""Process-wide OAuth collaborators. The SDK provider and the app API must share the same state store instance (with the
memory store a second instance would never see the first one's requests and codes), so both come from here."""
from __future__ import annotations

import time
from collections.abc import Callable
from functools import lru_cache

from app.core.config import settings
from app.mcp_server.oauth.config import OAuthConfig
from app.mcp_server.oauth.state import OAuthStateStore, build_state_store


@lru_cache
def get_oauth_config() -> OAuthConfig:
    return OAuthConfig.from_settings(settings)


@lru_cache
def get_oauth_state_store() -> OAuthStateStore:
    return build_state_store(settings)


def get_oauth_clock() -> Callable[[], float]:
    return time.time


def reset_oauth_singletons() -> None:
    """For tests that change settings: rebuild the config and the state store on next use."""
    get_oauth_config.cache_clear()
    get_oauth_state_store.cache_clear()
