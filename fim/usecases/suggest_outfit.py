"""fim/usecases/suggest_outfit.py — satisfies SuggestOutfitPort structurally.

Builds wearable combinations from the wardrobe (slot-aware, see outfit_candidates.py), scores each one through the
scorer port and returns the best `max_results`. Filtering by weather and occasion and the real reasoning text
belong to the rule-based scorer (BL-106, BL-107)."""
from __future__ import annotations

from fim.ports.outbound.outfit_scorer import OutfitScorerPort
from fim.schemas.outfit import OutfitCombo, OutfitSuggestRequest, OutfitSuggestResponse
from fim.usecases.outfit_candidates import build_candidates
from shared.exceptions import EmptyWardrobeError, OutfitScoringError
from shared.logger import setup_logger

logger = setup_logger(__name__)


def _placeholder_reasoning(piece_count: int) -> str:
    # Until the rule-based scorer explains its scores (BL-107), every outfit gets the same generic sentence.
    return f"A {piece_count}-piece look built from your wardrobe."


class SuggestOutfitUseCase:
    def __init__(self, scorer: OutfitScorerPort):
        self.scorer = scorer

    async def execute(self, request: OutfitSuggestRequest) -> OutfitSuggestResponse:
        if not request.garments:
            raise EmptyWardrobeError("No wardrobe items to build an outfit from")

        try:
            suggestions = []
            for candidate in build_candidates(request.garments):
                item_ids = [garment.id for garment in candidate]
                score = await self.scorer.score(item_ids)
                suggestions.append(
                    OutfitCombo(item_ids=item_ids, score=score, reasoning=_placeholder_reasoning(len(item_ids)))
                )
        except Exception as e:
            logger.error(f"Outfit scoring failed: {e}")
            raise OutfitScoringError("Could not generate outfit suggestions")

        # sort() is stable: equal scores keep the candidate order, which is the deterministic, diverse one.
        suggestions.sort(key=lambda c: c.score, reverse=True)
        return OutfitSuggestResponse(
            suggestions=suggestions[: request.max_results],
            model_version=self.scorer.model_version,
        )
