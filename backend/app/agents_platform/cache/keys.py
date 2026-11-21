"""
The exact part of a cache key: everything that changes the right answer apart from the wording of the question.

Similarity of meaning is decided separately (`similarity.py`); it is only ever compared *inside* one scope, so two
questions that sound alike but stand on different evidence, prompts, models or scripts never meet.

Why the evidence fingerprint instead of a document-set version counter: the lookup runs after the Knowledge agent has
retrieved, so the cache sees exactly which passages (and which household profile and bill) the model would be shown. A
document that is uploaded and now ranks, deleted, re-embedded or edited changes that set, so the fingerprint changes
and the old entry is simply never matched again. A counter would invalidate every entry of a user on any document
change, including documents no answer used, and would need every write path of the knowledge module to remember to
bump it. Retrieval scores are left out: they depend on the question's wording, and a paraphrase must be able to match.
"""
from __future__ import annotations

import hashlib
import json
import unicodedata
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

# Passage fields that vary with the question's wording rather than with the evidence itself.
_VOLATILE_PASSAGE_KEYS = frozenset({"score"})


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def _normalised_facts(facts: Mapping[str, Any]) -> dict[str, Any]:
    """The facts with retrieval scores dropped and passages in a stable order (ranking order depends on the wording)."""
    normal = dict(facts)
    knowledge = normal.get("knowledge")
    if isinstance(knowledge, Mapping) and isinstance(knowledge.get("passages"), list):
        passages = [
            {k: v for k, v in p.items() if k not in _VOLATILE_PASSAGE_KEYS} if isinstance(p, Mapping) else p
            for p in knowledge["passages"]
        ]
        normal["knowledge"] = {**knowledge, "passages": sorted(passages, key=_canonical)}
    return normal


def evidence_fingerprint(
    *,
    intents: Sequence[str],
    facts: Mapping[str, Any],
    analytics: Mapping[str, Any],
    freshness: Mapping[str, Any],
) -> str:
    """A digest of what the answer model is shown besides the question: intents, facts, analytics, freshness status."""
    payload = {
        "intents": sorted(intents),
        "facts": _normalised_facts(facts),
        "analytics": analytics,
        "freshness": (freshness or {}).get("status"),
    }
    return hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()


def script_of(text: str) -> str:
    """
    The writing system most letters of `text` use ("latin", "devanagari", ...), or "none".

    The assistant answers in the language it is asked in, and a multilingual embedder puts a Hindi question next to its
    English twin, so the script is part of the key. Romanised Hindi is Latin script: see known limit SC6 in doc 21.
    """
    counts: dict[str, int] = {}
    for char in text:
        if not char.isalpha():
            continue
        try:
            script = unicodedata.name(char).split(" ", 1)[0].lower()
        except ValueError:
            script = "unknown"
        counts[script] = counts.get(script, 0) + 1
    if not counts:
        return "none"
    return max(sorted(counts), key=counts.__getitem__)


@dataclass(frozen=True)
class CacheScope:
    """
    The exact key. Two requests can share an entry only when every field is equal.

    `user_id` is always part of it: a knowledge prompt always carries the asker's household profile (location, sizes,
    average bill) and may carry their private documents and latest bill, so every knowledge answer is personal and is
    never reused for another user (doc 21 §3).
    """

    user_id: uuid.UUID
    evidence: str
    prompt_version: str
    answer_model: str
    embedding_model: str
    script: str

    def digest(self) -> str:
        """Everything but the user, hashed: the user is the store's partition (one key per user, erased in one go)."""
        raw = "|".join((self.evidence, self.prompt_version, self.answer_model, self.embedding_model, self.script))
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]
