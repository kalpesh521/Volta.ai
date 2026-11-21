"""
Offline evaluation of the semantic cache threshold: labelled question pairs through the real cache code. No chat model.

    PYTHONPATH=. python -m app.agents_platform.cache.evaluate                    # local hashing embedder, no network
    PYTHONPATH=. python -m app.agents_platform.cache.evaluate --threshold 0.95
    PYTHONPATH=. python -m app.agents_platform.cache.evaluate --embedder configured   # AI_EMBEDDING_* (embedding calls only)
    PYTHONPATH=. python -m app.agents_platform.cache.evaluate --json

For each pair, question `a` is stored in a fresh in-memory cache under scope A, then question `b` is looked up under
scope B (the same scope, or one with exactly one key field changed). A pair whose `b` mentions a number is never looked
up (policy rule `has_numbers`), so it counts as a miss, as in production. The report gives hit precision and recall at
the threshold, a threshold sweep, and every wrong outcome.

Exit status 1 when a must-miss pair hits at the chosen threshold: a false hit is a wrong answer served with confidence,
so the threshold for a deployment must have none on this set (and on a set built from real traffic, doc 21 §6).

`--embedder configured` embeds about 75 short texts with the configured embedding provider: embedding calls only, zero
chat-model calls. The default makes no network call at all.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import uuid
from collections.abc import Sequence
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from app.agents_platform.cache.keys import CacheScope, script_of
from app.agents_platform.cache.policy import contrast_conflict, mentions_numbers
from app.agents_platform.cache.service import SemanticCache
from app.agents_platform.cache.similarity import cosine
from app.agents_platform.cache.store import CacheBounds, InMemorySemanticCacheStore
from app.modules.knowledge.embeddings import Embedder, HashingEmbedder

PAIRS_PATH = Path(__file__).with_name("eval_pairs.json")
SWEEP = (0.5, 0.6, 0.7, 0.75, 0.8, 0.85, 0.9, 0.92, 0.95, 0.98)
_USER_A = uuid.UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
_USER_B = uuid.UUID("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb")
_ANSWER = {"observation": "o", "explanation": "e", "recommendation": "r", "estimated_impact": "i"}


@dataclass(frozen=True)
class Pair:
    id: str
    kind: str
    expect: str  # hit | miss
    a: str
    b: str
    scope: str | None = None


@dataclass(frozen=True)
class Outcome:
    pair: Pair
    similarity: float
    looked_up: bool
    scope_equal: bool
    contrast: bool  # the two questions differ by a meaning-flipping word: never a match

    def hit(self, threshold: float) -> bool:
        return self.looked_up and self.scope_equal and not self.contrast and self.similarity >= threshold

    def correct(self, threshold: float) -> bool:
        return self.hit(threshold) == (self.pair.expect == "hit")


def load_pairs(path: Path = PAIRS_PATH) -> list[Pair]:
    return [Pair(**raw) for raw in json.loads(path.read_text(encoding="utf-8"))["pairs"]]


def _scope(question: str, embedding_model: str, user: uuid.UUID = _USER_A) -> CacheScope:
    return CacheScope(
        user_id=user,
        evidence="evidence-1",
        prompt_version="v6",
        answer_model="provider:answer-model",
        embedding_model=embedding_model,
        script=script_of(question),
    )


def _changed(scope: CacheScope, field: str | None) -> CacheScope:
    """Scope B: scope A with one key field changed (the script follows the question text by itself)."""
    if field == "user":
        return replace(scope, user_id=_USER_B)
    if field == "evidence":
        return replace(scope, evidence="evidence-2")  # a document uploaded, deleted or re-embedded
    if field == "prompt":
        return replace(scope, prompt_version="v7")
    if field == "model":
        return replace(scope, answer_model="provider:other-model")
    if field == "embedding":
        return replace(scope, embedding_model=f"{scope.embedding_model}-other")
    return scope


async def run_pair(pair: Pair, embedder: Embedder, threshold: float) -> Outcome:
    """One pair through `SemanticCache` (save a, find b). The similarity is measured even when the scopes differ."""
    cache = SemanticCache(InMemorySemanticCacheStore(CacheBounds(3600, 8, 64)), embedder, threshold=threshold)
    scope_a = _scope(pair.a, embedder.model_name)
    scope_b = _changed(_scope(pair.b, embedder.model_name), pair.scope)
    va, vb = await cache.embed(pair.a), await cache.embed(pair.b)
    similarity = cosine(va, vb) if va is not None and vb is not None else 0.0
    contrast = contrast_conflict(pair.a, pair.b)
    if va is None or vb is None or mentions_numbers(pair.b):
        return Outcome(pair, similarity, looked_up=False, scope_equal=scope_a == scope_b, contrast=contrast)
    await cache.save(scope_a.user_id, scope_a.digest(), question=pair.a, vector=va, answer=_ANSWER, model="m", tokens=1)
    found = await cache.find(scope_b.user_id, scope_b.digest(), vb, pair.b)
    equal = scope_a.user_id == scope_b.user_id and scope_a.digest() == scope_b.digest()
    if found is not None and not equal:
        raise AssertionError(f"pair {pair.id}: an entry was found across different scopes")  # the key itself is broken
    outcome = Outcome(pair, similarity, looked_up=True, scope_equal=equal, contrast=contrast)
    if (found is not None) != outcome.hit(threshold):
        raise AssertionError(f"pair {pair.id}: the cache and the report disagree")  # the report must model the real code
    return outcome


@dataclass(frozen=True)
class Report:
    embedding_model: str
    threshold: float
    pairs: int
    true_hits: int
    false_hits: int
    missed_hits: int
    precision: float
    recall: float
    false_hit_ids: list[str]
    missed_hit_ids: list[str]
    sweep: list[dict[str, float]]
    similarities: dict[str, float]


def _rates(outcomes: Sequence[Outcome], threshold: float) -> tuple[int, int, int, float, float]:
    tp = sum(1 for o in outcomes if o.hit(threshold) and o.pair.expect == "hit")
    fp = sum(1 for o in outcomes if o.hit(threshold) and o.pair.expect == "miss")
    fn = sum(1 for o in outcomes if not o.hit(threshold) and o.pair.expect == "hit")
    precision = tp / (tp + fp) if tp + fp else 1.0
    recall = tp / (tp + fn) if tp + fn else 1.0
    return tp, fp, fn, precision, recall


async def evaluate(embedder: Embedder, threshold: float, pairs: Sequence[Pair] | None = None) -> Report:
    pairs = list(pairs if pairs is not None else load_pairs())
    outcomes = [await run_pair(p, embedder, threshold) for p in pairs]
    tp, fp, fn, precision, recall = _rates(outcomes, threshold)
    sweep = []
    for t in SWEEP:
        _, sfp, _, sp, sr = _rates(outcomes, t)
        sweep.append({"threshold": t, "precision": round(sp, 3), "recall": round(sr, 3), "false_hits": sfp})
    return Report(
        embedding_model=embedder.model_name,
        threshold=threshold,
        pairs=len(pairs),
        true_hits=tp,
        false_hits=fp,
        missed_hits=fn,
        precision=round(precision, 3),
        recall=round(recall, 3),
        false_hit_ids=[o.pair.id for o in outcomes if o.hit(threshold) and o.pair.expect == "miss"],
        missed_hit_ids=[o.pair.id for o in outcomes if not o.hit(threshold) and o.pair.expect == "hit"],
        sweep=sweep,
        similarities={o.pair.id: round(o.similarity, 3) for o in outcomes},
    )


def _embedder(kind: str) -> Embedder:
    if kind == "local":
        return HashingEmbedder()
    from app.ai.config import get_ai_settings
    from app.modules.knowledge.embeddings import build_embedder

    return build_embedder(get_ai_settings())


def _print(report: Report) -> None:
    print(f"semantic cache offline eval: {report.pairs} pairs, embedder {report.embedding_model}, threshold {report.threshold}")
    print(f"  hits: {report.true_hits} right, {report.false_hits} false, {report.missed_hits} missed")
    print(f"  precision {report.precision:.3f}   recall {report.recall:.3f}")
    if report.false_hit_ids:
        print(f"  FALSE HITS (wrong answers): {', '.join(report.false_hit_ids)}")
    if report.missed_hit_ids:
        print(f"  missed paraphrases: {', '.join(report.missed_hit_ids)}")
    print("  threshold  precision  recall  false_hits")
    for row in report.sweep:
        print(f"  {row['threshold']:<9}  {row['precision']:<9}  {row['recall']:<6}  {int(row['false_hits'])}")


def main(argv: Sequence[str] | None = None) -> int:
    from app.ai.config import get_ai_settings

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--threshold", type=float, default=None, help="default: AI_SEMANTIC_CACHE_SIMILARITY")
    parser.add_argument("--embedder", choices=("local", "configured"), default="local")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    threshold = args.threshold if args.threshold is not None else get_ai_settings().AI_SEMANTIC_CACHE_SIMILARITY
    report = asyncio.run(evaluate(_embedder(args.embedder), threshold))
    if args.json:
        print(json.dumps(asdict(report), indent=2))
    else:
        _print(report)
    return 1 if report.false_hits else 0


if __name__ == "__main__":
    sys.exit(main())
