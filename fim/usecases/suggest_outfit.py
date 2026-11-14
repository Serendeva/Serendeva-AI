"""fim/usecases/suggest_outfit.py — satisfies SuggestOutfitPort structurally.

Builds wearable combinations from the wardrobe (slot-aware, see outfit_candidates.py), scores each one through the
scorer port and returns the best `max_results`, kept varied (outfit_selection.py). The real reasoning text is
BL-107; until then every outfit gets the same generic sentence."""
from __future__ import annotations

from fim.ports.outbound.outfit_scorer import OutfitScorerPort, ScoringContext
from fim.schemas.outfit import OutfitCombo, OutfitSuggestRequest, OutfitSuggestResponse
from fim.usecases.outfit_candidates import build_candidates
from fim.usecases.outfit_selection import ScoredCandidate, select_varied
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

        context = ScoringContext(
            occasion=request.occasion,
            weather=request.weather,
            preferences=request.preferences,
            recent_outfits=tuple(request.recent_outfits),
        )
        try:
            scored = []
            for candidate in build_candidates(request.garments):
                outfit_score = await self.scorer.score(candidate, context)
                scored.append(
                    ScoredCandidate(
                        item_ids=tuple(g.id for g in candidate), score=outfit_score.value, reasons=outfit_score.reasons
                    )
                )
        except Exception as e:
            logger.error(f"Outfit scoring failed: {e}")
            raise OutfitScoringError("Could not generate outfit suggestions")

        suggestions = [
            OutfitCombo(
                item_ids=list(pick.item_ids), score=pick.score, reasoning=_placeholder_reasoning(len(pick.item_ids))
            )
            for pick in select_varied(scored, request.max_results)
        ]
        return OutfitSuggestResponse(suggestions=suggestions, model_version=self.scorer.model_version)
