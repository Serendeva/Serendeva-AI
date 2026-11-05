from __future__ import annotations

import copy
import json
from pathlib import Path

from shared.contracts import parse_job
from worker.jobs.handlers.outfit_recommend import OutfitRecommendHandler

FIXTURE = json.loads((Path(__file__).parents[1] / "contracts/fixtures/outfit_job.json").read_text())


class Recommender:
    def __init__(self, ranked) -> None:  # noqa: ANN001
        self.ranked, self.calls = ranked, []

    async def rank(self, user_id, garment_ids, occasion, weather):  # noqa: ANN001
        self.calls.append((user_id, garment_ids, occasion, weather))
        return self.ranked


def job(payload: dict | None = None):  # noqa: ANN201
    payload = payload or FIXTURE
    return parse_job("outfit:recommend", payload, expected_job_id=payload["jobId"])


async def test_maps_ranked_combinations_onto_the_result_contract() -> None:
    parsed = job()
    ids = [g["id"] for g in parsed.data.garments]
    handler = OutfitRecommendHandler(Recommender([(ids[:2], 0.8)]), model_version="fim-test")
    result = (await handler.handle(parsed)).model_dump(mode="json", by_alias=True)
    outfit = result["outfits"][0]
    assert result["modelVersion"] == "fim-test"
    assert outfit["matchScore"] == 80.0  # 0-1 score -> the backend's 0-100 scale
    assert outfit["source"] == "WARDROBE" and outfit["reasoning"]
    assert [i["garmentId"] for i in outfit["items"]] == ids[:2]


async def test_never_returns_a_garment_that_was_not_in_the_snapshot() -> None:
    ids = [g["id"] for g in job().data.garments]
    handler = OutfitRecommendHandler(Recommender([([ids[0], "gar_invented"], 0.9)]), model_version="v")
    assert (await handler.handle(job())).outfits == []


async def test_honours_max_results() -> None:
    payload = copy.deepcopy(FIXTURE)
    payload["data"]["constraints"]["maxResults"] = 1
    parsed = job(payload)
    ids = [g["id"] for g in parsed.data.garments]
    handler = OutfitRecommendHandler(Recommender([(ids[:2], 0.9), (ids[:2], 0.8)]), model_version="v")
    assert len((await handler.handle(parsed)).outfits) == 1


async def test_a_wardrobe_too_small_to_dress_is_a_valid_empty_result() -> None:
    payload = copy.deepcopy(FIXTURE)
    payload["data"]["garments"] = payload["data"]["garments"][:1]
    recommender = Recommender([])
    result = await OutfitRecommendHandler(recommender, model_version="v").handle(job(payload))
    assert result.outfits == [] and recommender.calls == []
