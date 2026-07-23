"""fim/usecases/suggest_outfit.py — satisfies SuggestOutfitPort structurally.

Real version (Phase 1) will build combinations from wardrobe_item_ids
(Netflix-style filtering by formality/weather) then score each combo
via the scorer port (Spotify-style ranking), returning the top N."""
from itertools import combinations

from fim.ports.outbound.outfit_scorer import OutfitScorerPort
from fim.schemas.outfit import OutfitSuggestRequest, OutfitSuggestResponse, OutfitCombo
from shared.exceptions import EmptyWardrobeError, OutfitScoringError
from shared.logger import setup_logger

logger = setup_logger(__name__)


class SuggestOutfitUseCase:
    def __init__(self, scorer: OutfitScorerPort):
        self.scorer = scorer

    async def execute(self, request: OutfitSuggestRequest) -> OutfitSuggestResponse:
        if not request.wardrobe_item_ids:
            raise EmptyWardrobeError("No wardrobe items to build an outfit from")

        try:
            # Placeholder combo logic — real version filters by formality/weather first
            combos = list(combinations(request.wardrobe_item_ids, min(3, len(request.wardrobe_item_ids))))[:5]
            suggestions = []
            for combo in combos:
                score = await self.scorer.score(list(combo))
                suggestions.append(OutfitCombo(item_ids=list(combo), score=score))
        except Exception as e:
            logger.error(f"Outfit scoring failed: {e}")
            raise OutfitScoringError("Could not generate outfit suggestions")

        suggestions.sort(key=lambda c: c.score, reverse=True)
        return OutfitSuggestResponse(suggestions=suggestions)
