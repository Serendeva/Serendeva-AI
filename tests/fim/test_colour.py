from __future__ import annotations

import pytest

from fim.adapters.rule_based.colour import harmony, is_close, pair_harmony, parse_colour


def colour(text: str):  # noqa: ANN201
    parsed = parse_colour(text)
    assert parsed is not None
    return parsed


@pytest.mark.parametrize("text", [None, "", "red", "#12345", "#GGGGGG", "123456 ", "#1234567"])
def test_anything_but_a_hex_colour_is_unknown(text: str | None) -> None:
    assert parse_colour(text) is None


def test_a_neutral_goes_with_anything() -> None:
    assert pair_harmony(colour("#000000"), colour("#FF0000")) == 1.0
    assert pair_harmony(colour("#FFFFFF"), colour("#00AA00")) == 1.0


def test_close_hues_and_opposite_hues_work_but_a_clash_does_not() -> None:
    red, orange, cyan, lime = colour("#FF0000"), colour("#FF6600"), colour("#00FFFF"), colour("#88FF00")
    assert pair_harmony(red, orange) == 1.0  # analogous
    assert pair_harmony(red, cyan) > 0.8  # complementary
    assert pair_harmony(red, lime) < 0.5  # neither


def test_harmony_needs_two_colours() -> None:
    assert harmony([]) is None
    assert harmony([colour("#FF0000")]) is None


def test_harmony_is_the_mean_over_every_pair() -> None:
    clash = harmony([colour("#FF0000"), colour("#88FF00"), colour("#000000")])
    assert clash is not None and 0.3 < clash < 1.0


def test_a_disliked_colour_is_matched_by_nearness_not_equality() -> None:
    assert is_close(colour("#FF0000"), colour("#F20A0A"))
    assert not is_close(colour("#FF0000"), colour("#0000FF"))
