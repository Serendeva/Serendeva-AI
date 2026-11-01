"""OutfitRecommenderPort backed by the FIM running inside this process (FIM_ADAPTER=in_process).

This is the one place the worker reaches into fim/: through its inbound port and dependency wiring.
"""
from fim.dependencies.outfit import get_suggest_outfit_usecase
from fim.schemas.outfit import OutfitSuggestRequest


class InProcessFimRecommender:
    async def rank(self, user_id: str, garment_ids: list[str], occasion: str | None,
                   weather: dict | None) -> list[tuple[list[str], float]]:
        response = await get_suggest_outfit_usecase().execute(
            OutfitSuggestRequest(
                user_id=user_id,
                wardrobe_item_ids=garment_ids,
                event_formality=occasion,
                weather=weather,
            )
        )
        return [(combo.item_ids, combo.score) for combo in response.suggestions]
