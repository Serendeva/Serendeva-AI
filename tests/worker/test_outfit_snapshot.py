"""The snapshot's garments, user and recentOutfits are open dictionaries: nothing in them may raise."""
from __future__ import annotations

import copy
import json
from datetime import datetime, timezone
from pathlib import Path

from shared.contracts import parse_job
from worker.utils.outfit_snapshot import build_request

FIXTURE = json.loads((Path(__file__).parents[1] / "contracts/fixtures/outfit_job.json").read_text())
CATEGORIES = {"TOP", "BOTTOM", "DRESS", "OUTERWEAR", "FOOTWEAR", "ACCESSORY", "INNERWEAR", "ACTIVEWEAR"}


def request_for(mutate):  # noqa: ANN001, ANN201
    payload = copy.deepcopy(FIXTURE)
    mutate(payload["data"])
    parsed = parse_job("outfit:recommend", payload, expected_job_id=payload["jobId"])
    return build_request(parsed.data, user_id="u", categories=CATEGORIES)


def test_reads_every_field_the_scorer_needs() -> None:
    request = request_for(lambda data: None)
    top = request.garments[0]
    assert top.id == "garment_demo_top" and top.category == "TOP"
    assert top.seasons == ("SUMMER",) and top.last_worn_at == datetime(2026, 10, 20, 8, tzinfo=timezone.utc)
    assert request.user_id == "u" and request.max_results == 5


def test_a_field_of_the_wrong_type_becomes_unknown_instead_of_raising() -> None:
    def break_fields(data: dict) -> None:
        data["garments"][0].update(
            style=7, season="SUMMER", primaryColor=None, wearCount="3", lastWornAt="not a date", isFavorite="yes"
        )
        data["user"]["preferences"] = {"preferredStyles": "CASUAL", "dislikedColors": [1, "#FF0000", None]}
        data["recentOutfits"] = [{"garmentIds": "g1", "wornAt": 5}, {"garmentIds": ["a", 2, "b"]}]

    request = request_for(break_fields)
    top = request.garments[0]
    assert (top.style, top.seasons, top.primary_color) == (None, (), None)
    assert (top.wear_count, top.last_worn_at, top.is_favorite) == (0, None, False)
    assert request.preferences.preferred_styles == () and request.preferences.disliked_colors == ("#FF0000",)
    assert [o.garment_ids for o in request.recent_outfits] == [(), ("a", "b")]
    assert [o.worn_at for o in request.recent_outfits] == [None, None]


def test_a_boolean_is_not_a_wear_count() -> None:
    assert request_for(lambda data: data["garments"][0].update(wearCount=True)).garments[0].wear_count == 0


def test_preferences_missing_or_malformed_are_empty() -> None:
    assert request_for(lambda data: data["user"].pop("preferences")).preferences.preferred_styles == ()
    assert request_for(lambda data: data["user"].update(preferences=[])).preferences.disliked_colors == ()


def test_garments_without_an_id_or_with_an_unknown_category_are_dropped() -> None:
    def add_bad(data: dict) -> None:
        data["garments"] += [{"category": "TOP"}, {"id": "x", "category": "HAT"}, {"id": 5, "category": "TOP"}]

    assert [g.id for g in request_for(add_bad).garments] == ["garment_demo_top", "garment_demo_bottom"]


def test_a_repeated_id_is_kept_once() -> None:
    def duplicate(data: dict) -> None:
        data["garments"].append(copy.deepcopy(data["garments"][0]))

    assert [g.id for g in request_for(duplicate).garments].count("garment_demo_top") == 1


def test_weather_and_occasion_are_carried_over() -> None:
    def set_context(data: dict) -> None:
        data["weather"] = {"tempC": 31.5, "condition": "Clear", "isDaytime": True}
        data["occasion"] = "WORK"

    request = request_for(set_context)
    assert request.occasion == "WORK"
    assert (request.weather.temp_c, request.weather.condition, request.weather.is_daytime) == (31.5, "Clear", True)
