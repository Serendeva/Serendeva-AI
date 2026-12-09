"""`outfit:recommend` — rank outfit combinations from the snapshot in the job payload.

The worker never queries the database: the payload is a trimmed snapshot (CONTRACTS_AND_EVENTS.md §3.7).
The platform persists the outfits, checks ownership and READY status, and drops outfits under two pieces.
"""
from __future__ import annotations

from typing import get_args

from pydantic import BaseModel

from shared.contracts import ParsedJob
from shared.contracts.generated import Item, OutfitRecommendResult
from shared.exceptions import EmptyWardrobeError
from shared.logger import setup_logger
from worker.ports.outbound.outfit_recommender import OutfitRecommenderPort
from worker.utils.outfit_snapshot import build_request

logger = setup_logger(__name__)

JOB_TYPE = "outfit:recommend"
_MIN_ITEMS = 2
_CATEGORIES = frozenset(get_args(Item.model_fields["category"].annotation))  # from the generated contract


class OutfitRecommendHandler:
    job_type = JOB_TYPE

    def __init__(self, recommender: OutfitRecommenderPort) -> None:
        self._recommender = recommender

    async def handle(self, job: ParsedJob) -> BaseModel:
        data = job.data
        # Garments without an id, or with a category outside the contract enum, are unusable: the result
        # schema would reject them and the job would be retried for nothing, so they are left out.
        request = build_request(data, user_id=job.envelope.user_id or "", categories=_CATEGORIES)
        if len(request.garments) < _MIN_ITEMS:
            return self._result([])

        try:
            ranked_outfits = await self._recommender.recommend(request)
        except EmptyWardrobeError:
            return self._result([])

        category_by_id = {g.id: g.category for g in request.garments}
        outfits = []
        for ranked in ranked_outfits[: request.max_results]:
            if len(ranked.garment_ids) < _MIN_ITEMS or any(i not in category_by_id for i in ranked.garment_ids):
                continue
            outfits.append({
                "matchScore": round(max(0.0, min(ranked.score, 1.0)) * 100, 1),  # backend scale is 0-100
                "occasion": data.occasion,
                "source": "WARDROBE",
                "items": [{"garmentId": i, "catalogItemId": None, "category": category_by_id[i]}
                          for i in ranked.garment_ids],
                "reasoning": ranked.reasoning,
            })
        return self._result(outfits)

    def _result(self, outfits: list[dict[str, object]]) -> OutfitRecommendResult:
        return OutfitRecommendResult.model_validate(
            {"outfits": outfits, "modelVersion": self._recommender.model_version}
        )
