"""Deterministic fixtures with expected rankings for the rule-based scorer (BL-106)."""
from __future__ import annotations

from fim.adapters.rule_based.rule_scorer import MODEL_VERSION, RuleScorer
from fim.ports.outbound.outfit_scorer import ScoringContext
from fim.schemas.outfit import PreferencesInfo, RecentOutfitInfo, WeatherInfo
from tests.fim.factories import garment

WHITE, BLACK, RED, LIME, BLUE = "#FFFFFF", "#000000", "#FF0000", "#88FF00", "#0000FF"


async def value(garments, **context) -> float:  # noqa: ANN001, ANN003
    return (await RuleScorer().score(garments, ScoringContext(**context))).value


async def test_the_scorer_reports_its_own_version() -> None:
    assert RuleScorer.model_version == MODEL_VERSION == "fim-rules-1.0.0"


async def test_a_look_with_no_context_still_scores_between_zero_and_one() -> None:
    score = await value([garment("t", "TOP"), garment("b", "BOTTOM")])
    assert 0.0 <= score <= 1.0


async def test_matching_colours_beat_clashing_colours() -> None:
    harmonious = [garment("t", "TOP", primary_color=RED), garment("b", "BOTTOM", primary_color=BLACK)]
    clashing = [garment("t", "TOP", primary_color=RED), garment("b", "BOTTOM", primary_color=LIME)]
    assert await value(harmonious) > await value(clashing)


async def test_a_formal_look_beats_a_sporty_one_for_an_interview_and_the_reverse_for_sports() -> None:
    formal = [garment("t", "TOP", style="FORMAL"), garment("b", "BOTTOM", style="FORMAL")]
    sporty = [garment("t", "TOP", style="SPORTY"), garment("b", "BOTTOM", style="SPORTY")]
    assert await value(formal, occasion="INTERVIEW") > await value(sporty, occasion="INTERVIEW")
    assert await value(sporty, occasion="SPORTS") > await value(formal, occasion="SPORTS")


async def test_a_look_mixing_formal_and_sporty_pieces_scores_lower_than_a_consistent_one() -> None:
    mixed = [garment("t", "TOP", style="FORMAL"), garment("b", "BOTTOM", style="SPORTY")]
    consistent = [garment("t", "TOP", style="CASUAL"), garment("b", "BOTTOM", style="CASUAL")]
    assert await value(consistent) > await value(mixed)


async def test_a_jacket_is_right_for_cold_or_rain_and_wrong_for_heat() -> None:
    plain = [garment("t", "TOP"), garment("b", "BOTTOM")]
    layered = [*plain, garment("j", "OUTERWEAR")]
    cold, hot = (
        WeatherInfo(temp_c=5, condition="CLEAR", is_daytime=True),
        WeatherInfo(temp_c=33, condition="CLEAR", is_daytime=True),
    )
    rain = WeatherInfo(temp_c=30, condition="rain", is_daytime=True)  # wet beats hot, whatever the letter case
    assert await value(layered, weather=cold) > await value(plain, weather=cold)
    assert await value(layered, weather=rain) > await value(plain, weather=rain)
    assert await value(plain, weather=hot) > await value(layered, weather=hot)


async def test_mild_dry_weather_does_not_care_about_a_jacket() -> None:
    plain = [garment("t", "TOP"), garment("b", "BOTTOM")]
    mild = WeatherInfo(temp_c=22, condition="CLEAR", is_daytime=True)
    assert await value([*plain, garment("j", "OUTERWEAR")], weather=mild) == await value(plain, weather=mild)


async def test_winter_pieces_lose_on_a_hot_day_and_all_season_pieces_do_not() -> None:
    hot = WeatherInfo(temp_c=33, condition="CLEAR", is_daytime=True)
    winter = [garment("t", "TOP", seasons=("WINTER",)), garment("b", "BOTTOM", seasons=("WINTER",))]
    summer = [garment("t", "TOP", seasons=("SUMMER",)), garment("b", "BOTTOM", seasons=("SUMMER",))]
    anytime = [garment("t", "TOP", seasons=("ALL_SEASON",)), garment("b", "BOTTOM", seasons=("ALL_SEASON",))]
    assert await value(summer, weather=hot) > await value(winter, weather=hot)
    assert await value(anytime, weather=hot) == await value(summer, weather=hot)


async def test_preferred_styles_are_favoured() -> None:
    boho = [garment("t", "TOP", style="BOHEMIAN"), garment("b", "BOTTOM", style="BOHEMIAN")]
    sporty = [garment("t", "TOP", style="SPORTY"), garment("b", "BOTTOM", style="SPORTY")]
    prefs = PreferencesInfo(preferred_styles=("BOHEMIAN",))
    assert await value(boho, preferences=prefs) > await value(sporty, preferences=prefs)


async def test_a_disliked_colour_is_penalised_even_when_not_matched_exactly() -> None:
    near_red = [garment("t", "TOP", primary_color="#F01010"), garment("b", "BOTTOM", primary_color=WHITE)]
    blue = [garment("t", "TOP", primary_color=BLUE), garment("b", "BOTTOM", primary_color=WHITE)]
    prefs = PreferencesInfo(disliked_colors=(RED,))
    assert await value(blue, preferences=prefs) > await value(near_red, preferences=prefs)


async def test_repeating_a_recent_outfit_is_penalised() -> None:
    worn = [garment("t1", "TOP"), garment("b1", "BOTTOM")]
    fresh = [garment("t2", "TOP"), garment("b2", "BOTTOM")]
    recent = (RecentOutfitInfo(garment_ids=("t1", "b1")),)
    assert await value(fresh, recent_outfits=recent) > await value(worn, recent_outfits=recent)


async def test_rarely_worn_pieces_beat_worn_out_ones_and_a_favourite_helps() -> None:
    new = [garment("t", "TOP", wear_count=0), garment("b", "BOTTOM", wear_count=0)]
    old = [garment("t", "TOP", wear_count=40), garment("b", "BOTTOM", wear_count=40)]
    favourite = [garment("t", "TOP", wear_count=40, is_favorite=True), garment("b", "BOTTOM", wear_count=40)]
    assert await value(new) > await value(old)
    assert await value(favourite) > await value(old)


async def test_missing_data_does_not_move_the_score() -> None:
    look = [garment("t", "TOP"), garment("b", "BOTTOM")]
    assert await value(look) == await value(look, occasion=None, weather=None, preferences=PreferencesInfo())


async def test_an_unknown_style_or_occasion_is_ignored_not_an_error() -> None:
    look = [garment("t", "TOP", style="FUTURISTIC"), garment("b", "BOTTOM")]
    assert await value(look, occasion="MOON_LANDING") == await value(look)


async def test_reasons_name_the_strongest_factors_and_are_at_most_three() -> None:
    look = [
        garment("t", "TOP", style="FORMAL", primary_color=BLACK),
        garment("b", "BOTTOM", style="FORMAL", primary_color=WHITE),
    ]
    result = await RuleScorer().score(look, ScoringContext(occasion="INTERVIEW"))
    assert result.reasons and len(result.reasons) <= 3
    assert any("interview" in reason for reason in result.reasons)


async def test_the_same_input_gives_the_same_score() -> None:
    look = [garment("t", "TOP", style="CASUAL", primary_color=RED), garment("b", "BOTTOM", primary_color=BLACK)]
    context = ScoringContext(occasion="DAILY", weather=WeatherInfo(temp_c=20, condition="CLEAR", is_daytime=True))
    assert await RuleScorer().score(look, context) == await RuleScorer().score(look, context)
