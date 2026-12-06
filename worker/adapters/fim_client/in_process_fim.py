"""OutfitRecommenderPort backed by the FIM running inside this process (FIM_ADAPTER=in_process).

This is the one place the worker reaches into fim/: through its inbound port and dependency wiring. It maps the
port's types onto the FIM's own schemas and back.
"""
from __future__ import annotations

from fim.dependencies.outfit import get_model_version, get_suggest_outfit_usecase
from fim.schemas.outfit import (
    GarmentInfo,
    OutfitSuggestRequest,
    PreferencesInfo,
    RecentOutfitInfo,
    WeatherInfo,
)
from worker.ports.outbound.outfit_recommender import RankedOutfit, RecommendationRequest


class InProcessFimRecommender:
    def __init__(self) -> None:
        # Resolved once, at startup: a SCORER_ADAPTER with no adapter must stop the worker, not fail every job.
        self._model_version = get_model_version()

    @property
    def model_version(self) -> str:
        return self._model_version

    async def recommend(self, request: RecommendationRequest) -> tuple[RankedOutfit, ...]:
        weather = request.weather
        response = await get_suggest_outfit_usecase().execute(
            OutfitSuggestRequest(
                user_id=request.user_id,
                garments=[
                    GarmentInfo(
                        id=g.id,
                        category=g.category,
                        style=g.style,
                        seasons=g.seasons,
                        primary_color=g.primary_color,
                        wear_count=g.wear_count,
                        last_worn_at=g.last_worn_at,
                        is_favorite=g.is_favorite,
                    )
                    for g in request.garments
                ],
                preferences=PreferencesInfo(
                    preferred_styles=request.preferences.preferred_styles,
                    disliked_colors=request.preferences.disliked_colors,
                ),
                recent_outfits=[
                    RecentOutfitInfo(garment_ids=o.garment_ids, worn_at=o.worn_at) for o in request.recent_outfits
                ],
                occasion=request.occasion,
                weather=WeatherInfo(temp_c=weather.temp_c, condition=weather.condition, is_daytime=weather.is_daytime)
                if weather
                else None,
                max_results=request.max_results,
            )
        )
        return tuple(
            RankedOutfit(garment_ids=tuple(c.item_ids), score=c.score, reasoning=c.reasoning)
            for c in response.suggestions
        )
