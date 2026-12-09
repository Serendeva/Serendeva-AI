"""Colour maths for the rule-based scorer: harmony between "#RRGGBB" colours and distance to a disliked one."""
from __future__ import annotations

import colorsys
from dataclasses import dataclass

# Below this saturation (or value) a colour reads as a neutral: black, white, grey, beige, navy-ish darks.
NEUTRAL_SATURATION = 0.18
NEUTRAL_DARK_VALUE = 0.2
# Hue gaps (degrees) that look intentional together.
ANALOGOUS_MAX_GAP = 40.0
COMPLEMENTARY_MIN_GAP = 150.0
TRIADIC_GAP = 120.0
TRIADIC_TOLERANCE = 20.0
# Two colours closer than this in RGB (0-441) count as "the same colour" for a disliked-colour check.
DISLIKED_DISTANCE = 90.0


@dataclass(frozen=True)
class Colour:
    red: int
    green: int
    blue: int

    @property
    def _hsv(self) -> tuple[float, float, float]:
        return colorsys.rgb_to_hsv(self.red / 255, self.green / 255, self.blue / 255)

    @property
    def hue_degrees(self) -> float:
        return self._hsv[0] * 360

    @property
    def is_neutral(self) -> bool:
        _, saturation, value = self._hsv
        return saturation < NEUTRAL_SATURATION or value < NEUTRAL_DARK_VALUE


def parse_colour(text: str | None) -> Colour | None:
    """`Colour` for "#RRGGBB", or None for anything else (the payload is not trusted)."""
    if text is None or len(text) != 7 or text[0] != "#":
        return None
    try:
        return Colour(int(text[1:3], 16), int(text[3:5], 16), int(text[5:7], 16))
    except ValueError:
        return None


def _hue_gap(a: Colour, b: Colour) -> float:
    gap = abs(a.hue_degrees - b.hue_degrees) % 360
    return min(gap, 360 - gap)


def pair_harmony(a: Colour, b: Colour) -> float:
    """0 (clash) to 1 (harmonious) for two colours worn together."""
    if a.is_neutral or b.is_neutral:
        return 1.0
    gap = _hue_gap(a, b)
    if gap <= ANALOGOUS_MAX_GAP:
        return 1.0
    if gap >= COMPLEMENTARY_MIN_GAP:
        return 0.85
    if abs(gap - TRIADIC_GAP) <= TRIADIC_TOLERANCE:
        return 0.7
    return 0.3


def harmony(colours: list[Colour]) -> float | None:
    """Mean harmony over every pair of `colours`; None when there are fewer than two to compare."""
    pairs = [(a, b) for i, a in enumerate(colours) for b in colours[i + 1 :]]
    if not pairs:
        return None
    return sum(pair_harmony(a, b) for a, b in pairs) / len(pairs)


def is_close(a: Colour, b: Colour) -> bool:
    distance = float(
        ((a.red - b.red) ** 2 + (a.green - b.green) ** 2 + (a.blue - b.blue) ** 2) ** 0.5
    )
    return distance < DISLIKED_DISTANCE
