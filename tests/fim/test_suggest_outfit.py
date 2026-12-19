from __future__ import annotations

import pytest

from fim.adapters.mock.mock_scorer import MockScorer
from fim.adapters.rule_based.rule_scorer import RuleScorer
from fim.ports.outbound.outfit_scorer import OutfitScore
from fim.schemas.outfit import OutfitSuggestRequest, WeatherInfo
from fim.usecases.suggest_outfit import SuggestOutfitUseCase
from shared.exceptions import EmptyWardrobeError, OutfitScoringError
from tests.fim.factories import garment, many


def request(garments, **overrides):  # noqa: ANN001, ANN003, ANN201
    return OutfitSuggestRequest(user_id="u", garments=garments, **overrides)


async def test_three_tops_give_no_suggestion() -> None:
    response = await SuggestOutfitUseCase(MockScorer()).execute(request(many("t", "TOP", 3)))
    assert response.suggestions == []


async def test_an_empty_wardrobe_is_an_error_the_caller_maps_to_an_empty_result() -> None:
    with pytest.raises(EmptyWardrobeError):
        await SuggestOutfitUseCase(MockScorer()).execute(request([]))


async def test_max_results_limits_the_suggestions() -> None:
    wardrobe = many("t", "TOP", 4) + many("b", "BOTTOM", 4)
    response = await SuggestOutfitUseCase(MockScorer()).execute(request(wardrobe, max_results=3))
    assert len(response.suggestions) == 3


async def test_the_best_scores_come_first() -> None:
    class FavoursBottomTwo:
        model_version = "test"

        async def score(self, garments, context) -> OutfitScore:  # noqa: ANN001
            return OutfitScore(0.9 if any(g.id == "b2" for g in garments) else 0.1)

    wardrobe = many("t", "TOP", 3) + many("b", "BOTTOM", 3)
    response = await SuggestOutfitUseCase(FavoursBottomTwo()).execute(request(wardrobe, max_results=3))
    assert all("b2" in s.item_ids for s in response.suggestions)


async def test_every_suggestion_has_reasoning_and_the_scorers_model_version() -> None:
    wardrobe = [garment("t", "TOP"), garment("b", "BOTTOM")]
    response = await SuggestOutfitUseCase(MockScorer()).execute(request(wardrobe))
    assert response.model_version == MockScorer.model_version
    assert [s.item_ids for s in response.suggestions] == [["t", "b"]]
    assert all(s.reasoning for s in response.suggestions)


async def test_equal_scores_keep_the_candidate_order_so_a_rerun_gives_the_same_answer() -> None:
    wardrobe = many("t", "TOP", 4) + many("b", "BOTTOM", 4)
    first = await SuggestOutfitUseCase(MockScorer()).execute(request(wardrobe))
    second = await SuggestOutfitUseCase(MockScorer()).execute(request(wardrobe))
    assert [s.item_ids for s in first.suggestions] == [s.item_ids for s in second.suggestions]
    assert len({s.item_ids[0] for s in first.suggestions}) == 4  # not five looks built on one top


async def test_a_scorer_failure_becomes_a_scoring_error() -> None:
    class Broken:
        model_version = "test"

        async def score(self, garments, context) -> OutfitScore:  # noqa: ANN001
            raise RuntimeError("boom")

    with pytest.raises(OutfitScoringError):
        await SuggestOutfitUseCase(Broken()).execute(request([garment("t", "TOP"), garment("b", "BOTTOM")]))


async def test_the_request_context_reaches_the_scorer() -> None:
    seen = []

    class Spy:
        model_version = "test"

        async def score(self, garments, context) -> OutfitScore:  # noqa: ANN001
            seen.append(context)
            return OutfitScore(0.5)

    wardrobe = [garment("t", "TOP"), garment("b", "BOTTOM")]
    await SuggestOutfitUseCase(Spy()).execute(request(wardrobe, occasion="WORK"))
    assert seen[0].occasion == "WORK"


async def test_the_returned_set_is_varied_not_one_look_with_small_changes() -> None:
    class PrefersTopZero:
        model_version = "test"

        async def score(self, garments, context) -> OutfitScore:  # noqa: ANN001
            return OutfitScore(0.9 if garments[0].id == "t0" else 0.8)

    wardrobe = many("t", "TOP", 3) + many("b", "BOTTOM", 3)
    response = await SuggestOutfitUseCase(PrefersTopZero()).execute(request(wardrobe, max_results=3))
    assert len({s.item_ids[0] for s in response.suggestions}) > 1


async def test_reasoning_is_what_the_scorer_said_about_the_look() -> None:
    class Explains:
        model_version = "test"

        async def score(self, garments, context) -> OutfitScore:  # noqa: ANN001
            return OutfitScore(0.8, ("First reason.", "Second reason."))

    wardrobe = [garment("t", "TOP"), garment("b", "BOTTOM")]
    response = await SuggestOutfitUseCase(Explains()).execute(request(wardrobe))
    assert response.suggestions[0].reasoning == "First reason. Second reason."


async def test_a_scorer_with_nothing_to_say_gets_a_plain_sentence_not_an_empty_string() -> None:
    wardrobe = [garment("t", "TOP"), garment("b", "BOTTOM"), garment("j", "OUTERWEAR")]
    response = await SuggestOutfitUseCase(MockScorer()).execute(request(wardrobe))
    for suggestion in response.suggestions:
        assert suggestion.reasoning == f"A {len(suggestion.item_ids)}-piece look built from your wardrobe."


async def test_the_rule_scorer_explains_why_a_look_was_picked_for_the_occasion_and_weather() -> None:
    wardrobe = [
        garment("t", "TOP", style="FORMAL", primary_color="#000000"),
        garment("b", "BOTTOM", style="FORMAL", primary_color="#FFFFFF"),
        garment("j", "OUTERWEAR", style="FORMAL"),
    ]
    weather = WeatherInfo(temp_c=5, condition="CLEAR", is_daytime=True)
    response = await SuggestOutfitUseCase(RuleScorer()).execute(
        request(wardrobe, occasion="INTERVIEW", weather=weather)
    )
    best = response.suggestions[0]
    assert best.item_ids == ["t", "b", "j"]
    assert "interview" in best.reasoning and "layer" in best.reasoning
    assert response.model_version == "fim-rules-1.0.0"
    assert not any(piece in best.reasoning for piece in ("#000000", "#FFFFFF"))  # no colours or ids in the text
