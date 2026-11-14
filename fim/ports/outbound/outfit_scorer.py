"""Outbound port — what suggest_outfit usecase calls out to.
Real adapters: adapters/rule_based/ (Phase 1), adapters/polyvore_gnn/ (Phase 2)."""
from typing import Protocol


class OutfitScorerPort(Protocol):
    model_version: str
    """Reported to the platform with every result, so a score can be traced to the scorer that made it."""

    async def score(self, item_ids: list[str]) -> float:
        """Returns a compatibility score, higher is better."""
        ...
