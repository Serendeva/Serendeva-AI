from __future__ import annotations

import copy
import json
from pathlib import Path

from shared.contracts import parse_job
from shared.exceptions import EmptyWardrobeError
from worker.jobs.handlers.outfit_recommend import OutfitRecommendHandler
from worker.ports.outbound.outfit_recommender import RankedOutfit, RecommendationRequest

FIXTURE = json.loads((Path(__file__).parents[1] / "contracts/fixtures/outfit_job.json").read_text())


class Recommender:
    model_version = "fim-test"

    def __init__(self, ranked: list[RankedOutfit] | Exception) -> None:
        self.ranked, self.requests = ranked, []

    async def recommend(self, request: RecommendationRequest) -> tuple[RankedOutfit, ...]:
        self.requests.append(request)
        if isinstance(self.ranked, Exception):
            raise self.ranked
        return tuple(self.ranked)


def ranked(ids: list[str], score: float = 0.8, reasoning: str = "because") -> RankedOutfit:
    return RankedOutfit(garment_ids=tuple(ids), score=score, reasoning=reasoning)


def job(payload: dict | None = None):  # noqa: ANN201
    payload = payload or FIXTURE
    return parse_job("outfit:recommend", payload, expected_job_id=payload["jobId"])


async def test_maps_ranked_combinations_onto_the_result_contract() -> None:
    parsed = job()
    ids = [g["id"] for g in parsed.data.garments]
    handler = OutfitRecommendHandler(Recommender([ranked(ids[:2], 0.8, "A fine pair")]))
    result = (await handler.handle(parsed)).model_dump(mode="json", by_alias=True)
    outfit = result["outfits"][0]
    assert result["modelVersion"] == "fim-test"
    assert outfit["matchScore"] == 80.0  # 0-1 score -> the backend's 0-100 scale
    assert outfit["source"] == "WARDROBE" and outfit["reasoning"] == "A fine pair"
    assert [i["garmentId"] for i in outfit["items"]] == ids[:2]


async def test_hands_the_recommender_the_whole_typed_snapshot() -> None:
    recommender = Recommender([])
    await OutfitRecommendHandler(recommender).handle(job())
    [request] = recommender.requests
    top = next(g for g in request.garments if g.category == "TOP")
    assert (top.style, top.primary_color, top.wear_count, top.is_favorite) == ("CASUAL", "#FFFFFF", 2, True)
    assert request.preferences.preferred_styles == ("CASUAL",)
    assert request.preferences.disliked_colors == ("#FF0000",)
    assert request.max_results == 5 and request.occasion is None


async def test_never_returns_a_garment_that_was_not_in_the_snapshot() -> None:
    ids = [g["id"] for g in job().data.garments]
    handler = OutfitRecommendHandler(Recommender([ranked([ids[0], "gar_invented"], 0.9)]))
    assert (await handler.handle(job())).outfits == []


async def test_honours_max_results() -> None:
    payload = copy.deepcopy(FIXTURE)
    payload["data"]["constraints"]["maxResults"] = 1
    parsed = job(payload)
    ids = [g["id"] for g in parsed.data.garments]
    handler = OutfitRecommendHandler(Recommender([ranked(ids[:2], 0.9), ranked(ids[:2], 0.8)]))
    assert len((await handler.handle(parsed)).outfits) == 1


async def test_a_wardrobe_too_small_to_dress_is_a_valid_empty_result() -> None:
    payload = copy.deepcopy(FIXTURE)
    payload["data"]["garments"] = payload["data"]["garments"][:1]
    recommender = Recommender([])
    result = await OutfitRecommendHandler(recommender).handle(job(payload))
    assert result.outfits == [] and recommender.requests == []
    assert result.model_version == "fim-test"  # an empty run still names the scorer


async def test_an_empty_wardrobe_error_from_the_recommender_is_a_valid_empty_result() -> None:
    result = await OutfitRecommendHandler(Recommender(EmptyWardrobeError("none"))).handle(job())
    assert result.outfits == [] and result.model_version == "fim-test"
