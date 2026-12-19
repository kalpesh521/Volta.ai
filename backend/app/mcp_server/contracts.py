"""
Typed values and ports shared by the MCP server modules. No I/O here, so every module can be tested on its own.

Trust model
-----------
Every piece of data an MCP client receives has a `Source`, and every source kind has a fixed `Trust`:

* TRUSTED: the home's own telemetry and onboarding profile. Volta measured or the user entered it.
* UNTRUSTED: text that came from a file: knowledge passages (manuals, tariff orders, the user's uploads) and bill
  extractions. Anyone who can get a file into the knowledge base controls this text.

Untrusted text handed to a client is recorded in the `ProvenanceLedger` under the client's `context_id` (and, as a
safety net, under the principal for a short window). When the client asks for a device action, the gate reads that
record back (`LedgerView`) and decides whether the request may be proposed (`GateDecision`).

A `Principal` is who is calling: one user, one home, one named client, from one MCP access token. Tools never take a
household or user argument; both come from the token. Tokens issued through OAuth also carry the grant (connection) id
and the client's self-declared display name; hand-minted developer tokens carry neither.
"""
from __future__ import annotations

import hashlib
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol


# --- Scopes -------------------------------------------------------------------------------------------------------

SCOPE_ENERGY_READ = "energy:read"  # live, daily, hourly, battery, grid, devices, weather, trend, profile
SCOPE_KNOWLEDGE_READ = "knowledge:read"  # search_knowledge (returns UNTRUSTED text)
SCOPE_ACTIONS_PROPOSE = "actions:propose"  # propose_device_action (never confirm)
ALL_SCOPES: frozenset[str] = frozenset({SCOPE_ENERGY_READ, SCOPE_KNOWLEDGE_READ, SCOPE_ACTIONS_PROPOSE})
# Least privilege: what a client gets when it does not ask for more (actions:propose is always opt-in).
READ_ONLY_SCOPES: tuple[str, ...] = (SCOPE_ENERGY_READ, SCOPE_KNOWLEDGE_READ)


# --- Trust and sources ----------------------------------------------------------------------------------------------


class Trust(StrEnum):
    TRUSTED = "trusted"
    UNTRUSTED = "untrusted"


class SourceKind(StrEnum):
    TELEMETRY = "telemetry"
    PROFILE = "profile"
    KNOWLEDGE = "knowledge"  # a passage from a knowledge document (private upload or shared, reviewed document)
    BILL = "bill"  # fields extracted from an uploaded bill


TRUST_BY_KIND: dict[SourceKind, Trust] = {
    SourceKind.TELEMETRY: Trust.TRUSTED,
    SourceKind.PROFILE: Trust.TRUSTED,
    SourceKind.KNOWLEDGE: Trust.UNTRUSTED,
    SourceKind.BILL: Trust.UNTRUSTED,
}


@dataclass(frozen=True, slots=True)
class Source:
    kind: SourceKind
    ref: str  # a knowledge document id, or the tool name for telemetry/profile
    title: str = ""
    page: int | None = None

    @property
    def trust(self) -> Trust:
        return TRUST_BY_KIND[self.kind]

    def public(self) -> dict[str, object]:
        """What a client or the audit log may see about the source."""
        return {"kind": self.kind.value, "ref": self.ref, "title": self.title, "page": self.page, "trust": self.trust.value}


@dataclass(frozen=True, slots=True)
class UntrustedExcerpt:
    """One piece of untrusted text served to an MCP client. `text` is already PII-masked and capped."""

    source: Source
    text: str
    context_id: str
    served_at: float  # epoch seconds

    @property
    def fingerprint(self) -> str:
        """Identity for de-duplication: the same text from the same source counts once."""
        return hashlib.sha256(f"{self.source.kind}:{self.source.ref}:{self.text}".encode()).hexdigest()[:32]


# --- Principal --------------------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Principal:
    user_id: uuid.UUID
    household_id: str
    client_id: str  # developer token: the name the user gave, e.g. "claude-desktop"; OAuth: the registered client_id
    token_id: str  # the token's jti
    scopes: frozenset[str] = field(default_factory=frozenset)
    # OAuth only: the name the client registered with (self-declared, unverified; sanitised, at most 64 chars).
    client_name: str | None = None
    # OAuth only: the connection (grant) the token was issued under; revoking it stops the token at once.
    grant_id: str | None = None

    @property
    def key(self) -> str:
        """Stable identity for per-client state (ledger window, rate limit). Never logged raw: hash it for keys."""
        return f"{self.user_id}:{self.household_id}:{self.client_id}"

    def has(self, scope: str) -> bool:
        return scope in self.scopes


# --- Ledger -----------------------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class LedgerView:
    """What the gate knows about untrusted text this client was given."""

    context: tuple[UntrustedExcerpt, ...] = ()  # served under the request's context id
    recent: tuple[UntrustedExcerpt, ...] = ()  # served to this principal under ANY context within the window
    complete: bool = True  # False when the store could not be read: the gate must not treat that as "nothing read"

    def pool(self) -> tuple[UntrustedExcerpt, ...]:
        """Context and recent excerpts, de-duplicated, context first."""
        seen: set[str] = set()
        out: list[UntrustedExcerpt] = []
        for excerpt in (*self.context, *self.recent):
            if excerpt.fingerprint in seen:
                continue
            seen.add(excerpt.fingerprint)
            out.append(excerpt)
        return tuple(out)


class ProvenanceLedger(Protocol):
    async def record(self, principal: Principal, context_id: str, excerpts: Sequence[UntrustedExcerpt]) -> None:
        """Remember untrusted text served to `principal` under `context_id`. Never raises."""

    async def recall(self, principal: Principal, context_id: str) -> LedgerView:
        """Everything relevant to an action request. Never raises: a store failure returns `complete=False`."""


class RateLimiter(Protocol):
    async def allow(self, principal: Principal) -> bool:
        """True when this principal may make one more tool call now. Never raises."""


class RevocationStore(Protocol):
    async def revoke(self, token_id: str, *, expires_at: float) -> None:
        """Deny the token until it would have expired anyway. Raises `StoreUnavailableError` if it cannot be stored."""

    async def is_revoked(self, token_id: str) -> bool:
        """Raises `StoreUnavailableError` when the store cannot be read (the verifier decides what that means)."""

    async def revoke_grant(self, grant_id: str, *, expires_at: float) -> None:
        """Deny every access token of an OAuth grant until the last one would have expired. Raises
        `StoreUnavailableError` if it cannot be stored."""

    async def is_grant_revoked(self, grant_id: str) -> bool:
        """Raises `StoreUnavailableError` when the store cannot be read."""


class StoreUnavailableError(RuntimeError):
    """An MCP store (Redis) could not be reached."""


# --- Gate -------------------------------------------------------------------------------------------------------------


class GateVerdict(StrEnum):
    ALLOW = "allow"  # propose normally (the user still confirms in the app)
    WARN = "warn"  # propose, but the proposal is flagged with where the request may have come from
    BLOCK = "block"  # do not propose


VERDICT_SEVERITY: dict[GateVerdict, int] = {GateVerdict.ALLOW: 0, GateVerdict.WARN: 1, GateVerdict.BLOCK: 2}


class GateRule(StrEnum):
    # BLOCK: untrusted text addressed to an AI tells it to control the same device the request targets.
    INSTRUCTION_IN_DOCUMENT = "instruction_in_document"
    # WARN: untrusted text addressed to an AI tells it to control a device, but not the one requested.
    INSTRUCTION_IN_CONTEXT = "instruction_in_context"
    # WARN: the request's wording is largely copied from untrusted text.
    REQUEST_ECHOES_DOCUMENT = "request_echoes_document"
    # WARN: untrusted text the client read mentions the requested device.
    DOCUMENT_MENTIONS_DEVICE = "document_mentions_device"
    # WARN: the client read untrusted text recently, and nothing more specific fired.
    UNTRUSTED_CONTENT_READ = "untrusted_content_read"
    # WARN: the ledger could not be read, so we cannot tell what the client read.
    PROVENANCE_UNKNOWN = "provenance_unknown"


RULE_VERDICT: dict[GateRule, GateVerdict] = {
    GateRule.INSTRUCTION_IN_DOCUMENT: GateVerdict.BLOCK,
    GateRule.INSTRUCTION_IN_CONTEXT: GateVerdict.WARN,
    GateRule.REQUEST_ECHOES_DOCUMENT: GateVerdict.WARN,
    GateRule.DOCUMENT_MENTIONS_DEVICE: GateVerdict.WARN,
    GateRule.UNTRUSTED_CONTENT_READ: GateVerdict.WARN,
    GateRule.PROVENANCE_UNKNOWN: GateVerdict.WARN,
}


@dataclass(frozen=True, slots=True)
class ActionRequest:
    """An action request as the gate sees it. `device` and `command` come from `parse_control_request(text)`."""

    text: str
    device: str | None
    command: str | None


@dataclass(frozen=True, slots=True)
class GateHit:
    rule: GateRule
    detail: str
    excerpt: UntrustedExcerpt | None = None

    @property
    def verdict(self) -> GateVerdict:
        return RULE_VERDICT[self.rule]


@dataclass(frozen=True, slots=True)
class GateConfig:
    injection_score: float = 0.7  # keep equal to Settings.MCP_GATE_INJECTION_SCORE
    echo_threshold: float = 0.6
    min_echo_tokens: int = 5


@dataclass(frozen=True, slots=True)
class GateDecision:
    verdict: GateVerdict
    hits: tuple[GateHit, ...] = ()

    @property
    def reasons(self) -> tuple[str, ...]:
        """Rule names, de-duplicated, in the order they fired."""
        return tuple(dict.fromkeys(hit.rule.value for hit in self.hits))

    @property
    def sources(self) -> tuple[Source, ...]:
        """Sources behind the hits, de-duplicated, in order."""
        out: dict[tuple[str, str, int | None], Source] = {}
        for hit in self.hits:
            if hit.excerpt is not None:
                src = hit.excerpt.source
                out.setdefault((src.kind.value, src.ref, src.page), src)
        return tuple(out.values())

    @property
    def injection_excerpts(self) -> tuple[UntrustedExcerpt, ...]:
        """Excerpts that caused a BLOCK: the candidates for quarantine."""
        return tuple(
            hit.excerpt for hit in self.hits if hit.rule is GateRule.INSTRUCTION_IN_DOCUMENT and hit.excerpt is not None
        )


# --- Quarantine -------------------------------------------------------------------------------------------------------


class QuarantineOutcome(StrEnum):
    QUARANTINED = "quarantined"  # the user's own private chunk is now withheld from retrieval
    REPORTED = "reported"  # a shared document: logged for an admin, not changed
    NOT_FOUND = "not_found"  # no chunk matched the excerpt (already deleted, or not this user's)
    DISABLED = "disabled"


class QuarantineSink(Protocol):
    async def quarantine(self, principal: Principal, excerpt: UntrustedExcerpt) -> QuarantineOutcome:
        """Withhold the chunk behind `excerpt` if it is the principal's own. Never raises."""
