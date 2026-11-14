"""Picks the outfits to return from the scored candidates, keeping the set varied.

Plain top-N would hand back five looks that differ in one sock. Each pick is the candidate with the best score
after a deduction for how much it shares with the looks already picked (greedy, maximal-marginal-relevance style).
Deterministic: equal adjusted scores keep candidate order.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

# Score points taken off per unit of overlap (0 = nothing shared, 1 = the same pieces) with the closest pick.
DIVERSITY_PENALTY = 0.3


@dataclass(frozen=True)
class ScoredCandidate:
    item_ids: tuple[str, ...]
    score: float
    reasons: tuple[str, ...] = ()


def _overlap(a: ScoredCandidate, b: ScoredCandidate) -> float:
    shared = set(a.item_ids) & set(b.item_ids)
    return len(shared) / len(set(a.item_ids) | set(b.item_ids))


def select_varied(candidates: Sequence[ScoredCandidate], limit: int) -> list[ScoredCandidate]:
    """At most `limit` of `candidates`, best first, each adjusted for similarity to the ones before it."""
    remaining = list(candidates)
    picked: list[ScoredCandidate] = []
    while remaining and len(picked) < limit:
        best = max(
            remaining,
            key=lambda c: c.score - DIVERSITY_PENALTY * max((_overlap(c, p) for p in picked), default=0.0),
        )  # max() returns the first of equal keys, so candidate order breaks ties
        remaining.remove(best)
        picked.append(best)
    return picked
