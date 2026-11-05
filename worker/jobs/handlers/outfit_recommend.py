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

logger = setup_logger(__name__)

JOB_TYPE = "outfit:recommend"
_MIN_ITEMS = 2
_CATEGORIES = frozenset(get_args(Item.model_fields["category"].annotation))  # from the generated contract


class OutfitRecommendHandler:
    job_type = JOB_TYPE

    def __init__(self, recommender: OutfitRecommenderPort, *, model_version: str) -> None:
        self._recommender = recommender
        self._model_version = model_version

    async def handle(self, job: ParsedJob) -> BaseModel:
        data = job.data
        # id -> category from the trimmed projection. Entries without an id, or with a category outside the
        # contract enum, are unusable: the result schema would reject them and the job would be retried for
        # nothing, so they are left out of the wardrobe instead.
        category_by_id = {
            g["id"]: g["category"]
            for g in data.garments
            if isinstance(g.get("id"), str) and g.get("category") in _CATEGORIES
        }
        if len(category_by_id) < _MIN_ITEMS:
            return self._result([])

        try:
            ranked = await self._recommender.rank(
                job.envelope.user_id or "",
                list(category_by_id),
                data.occasion,
                data.weather.model_dump() if data.weather else None,
            )
        except EmptyWardrobeError:
            return self._result([])

        outfits = []
        for garment_ids, score in ranked[: data.constraints.max_results]:
            if len(garment_ids) < _MIN_ITEMS or any(i not in category_by_id for i in garment_ids):
                continue
            outfits.append({
                "matchScore": round(max(0.0, min(score, 1.0)) * 100, 1),  # backend scale is 0-100
                "occasion": data.occasion,
                "source": "WARDROBE",
                "items": [{"garmentId": i, "catalogItemId": None, "category": category_by_id[i]}
                          for i in garment_ids],
                "reasoning": f"A {len(garment_ids)}-piece look built from your wardrobe.",
            })
        return self._result(outfits)

    def _result(self, outfits: list[dict]) -> OutfitRecommendResult:
        return OutfitRecommendResult.model_validate({"outfits": outfits, "modelVersion": self._model_version})
