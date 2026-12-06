"""Fake OutfitScorerPort implementation, for tests and local wiring (SCORER_ADAPTER=mock)."""
from __future__ import annotations

from collections.abc import Sequence

from fim.ports.outbound.outfit_scorer import OutfitScore, ScoringContext
from fim.schemas.outfit import GarmentInfo


class MockScorer:
    model_version = "fim-mock-0.1.0"

    async def score(self, garments: Sequence[GarmentInfo], context: ScoringContext) -> OutfitScore:
        return OutfitScore(value=0.75)
