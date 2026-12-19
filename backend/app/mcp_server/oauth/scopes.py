"""What each MCP scope means to the person approving it on the consent page."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from app.mcp_server.contracts import (
    READ_ONLY_SCOPES,
    SCOPE_ACTIONS_PROPOSE,
    SCOPE_ENERGY_READ,
    SCOPE_KNOWLEDGE_READ,
)


@dataclass(frozen=True, slots=True)
class ScopeInfo:
    scope: str
    label: str
    description: str
    default_selected: bool
    sensitive: bool


SCOPE_CATALOGUE: dict[str, ScopeInfo] = {
    SCOPE_ENERGY_READ: ScopeInfo(
        scope=SCOPE_ENERGY_READ,
        label="Read your energy data",
        description="Live and historical solar, battery, grid and device readings, weather, and your system profile.",
        default_selected=True,
        sensitive=False,
    ),
    SCOPE_KNOWLEDGE_READ: ScopeInfo(
        scope=SCOPE_KNOWLEDGE_READ,
        label="Search your documents",
        description="Search manuals, tariff documents and the bills and warranties you uploaded.",
        default_selected=True,
        sensitive=False,
    ),
    SCOPE_ACTIONS_PROPOSE: ScopeInfo(
        scope=SCOPE_ACTIONS_PROPOSE,
        label="Ask to switch devices — you confirm each action in Volta",
        description="Propose turning a device on or off. Nothing happens until you confirm it in the Volta app.",
        default_selected=False,
        sensitive=True,
    ),
}

DEFAULT_CLIENT_SCOPES: tuple[str, ...] = READ_ONLY_SCOPES


def ordered(scopes: Iterable[str]) -> list[str]:
    """Known scopes in catalogue order (read before write), de-duplicated; unknown ones dropped."""
    wanted = set(scopes)
    return [scope for scope in SCOPE_CATALOGUE if scope in wanted]
