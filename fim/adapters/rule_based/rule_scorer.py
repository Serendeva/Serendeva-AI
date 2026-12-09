"""Rule-based OutfitScorerPort (Phase 1): a weighted average of explainable factors.

Each factor looks at one thing (colour harmony, formality for the occasion, weather, season, preferences, disliked
colours, repetition, how little the pieces were worn) and returns a score from 0 to 1, or nothing when the request
carries no data for it. A factor with no data takes no part: a missing forecast or an empty preference list never
pulls a score up or down. The weights are named constants; change them together with `MODEL_VERSION`, so a score
can always be traced to the rules that made it.

Not used yet: how long ago a piece was worn. The request has no "today", and a scorer that reads the clock would
give a different answer on a re-run of the same job. Wear counts and the recent-outfit list stand in for it.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from fim.adapters.rule_based import colour
from fim.ports.outbound.outfit_scorer import OutfitScore, ScoringContext
from fim.schemas.outfit import GarmentInfo

MODEL_VERSION = "fim-rules-1.0.0"

# How much each factor counts. Relative sizes matter, not the total.
WEIGHT_OCCASION = 3.0
WEIGHT_WEATHER = 3.0
WEIGHT_DISLIKED_COLOURS = 3.0
WEIGHT_COLOUR_HARMONY = 2.0
WEIGHT_SEASON = 2.0
WEIGHT_PREFERRED_STYLES = 2.0
WEIGHT_NOT_REPEATED = 2.0
WEIGHT_STYLE_COHERENCE = 1.5
WEIGHT_UNDER_WORN = 1.0
WEIGHT_FAVOURITE = 0.5

# 0 = sportswear, 1 = black tie. Garment styles are the contract's `style` values.
STYLE_FORMALITY = {
    "FORMAL": 1.0,
    "TRADITIONAL": 0.7,
    "SMART_CASUAL": 0.65,
    "VINTAGE": 0.4,
    "CASUAL": 0.35,
    "BOHEMIAN": 0.3,
    "STREETWEAR": 0.25,
    "SPORTY": 0.1,
}
# How formal each contract occasion wants the look to be.
OCCASION_FORMALITY = {
    "FORMAL_EVENT": 0.95,
    "INTERVIEW": 0.9,
    "WEDDING": 0.85,
    "WORK": 0.7,
    "DATE": 0.6,
    "PARTY": 0.5,
    "DAILY": 0.4,
    "CASUAL_OUTING": 0.3,
    "TRAVEL": 0.3,
    "SPORTS": 0.05,
}

COLD_C = 12.0  # at or below: wants a layer
HOT_C = 28.0  # at or above: a layer is too much
WET_CONDITIONS = frozenset({"RAIN", "DRIZZLE", "THUNDERSTORM", "SNOW"})  # the `condition` strings are free text
# Seasons a garment may belong to and still suit a day at this temperature (upper bounds, in order).
SEASONS_BY_TEMPERATURE = (
    (12.0, frozenset({"WINTER", "AUTUMN"})),
    (20.0, frozenset({"SPRING", "AUTUMN"})),
    (27.0, frozenset({"SPRING", "SUMMER"})),
)
HOT_SEASONS = frozenset({"SUMMER"})
ALL_SEASON = "ALL_SEASON"

UNDER_WORN_HALF_LIFE = 5.0  # wears after which a piece's freshness score halves
STRONG_SCORE = 0.75  # a factor at or above this is worth saying (BL-107 turns reasons into sentences)
WEAK_SCORE = 0.4
MAX_REASONS = 3

OUTERWEAR = "OUTERWEAR"


@dataclass(frozen=True)
class Factor:
    weight: float
    score: float  # 0 to 1
    good: str  # said when the factor is strong
    bad: str  # said when it is weak


def _formality(garments: Sequence[GarmentInfo]) -> list[float]:
    return [STYLE_FORMALITY[g.style] for g in garments if g.style in STYLE_FORMALITY]


def _clamp(value: float) -> float:
    return max(0.0, min(value, 1.0))


def _colour_harmony(garments: Sequence[GarmentInfo]) -> Factor | None:
    colours = [c for g in garments if (c := colour.parse_colour(g.primary_color))]
    value = colour.harmony(colours)
    if value is None:
        return None
    return Factor(WEIGHT_COLOUR_HARMONY, value, "The colours work well together.", "The colours clash a little.")


def _occasion(garments: Sequence[GarmentInfo], context: ScoringContext) -> Factor | None:
    target = OCCASION_FORMALITY.get(context.occasion or "")
    levels = _formality(garments)
    if target is None or not levels:
        return None
    gap = abs(sum(levels) / len(levels) - target)
    label = (context.occasion or "").replace("_", " ").lower()
    return Factor(
        WEIGHT_OCCASION,
        _clamp(1 - gap),
        f"The dress level suits {label}.",
        f"The dress level is off for {label}.",
    )


def _style_coherence(garments: Sequence[GarmentInfo]) -> Factor | None:
    levels = _formality(garments)
    if len(levels) < 2:
        return None
    return Factor(
        WEIGHT_STYLE_COHERENCE,
        _clamp(1 - (max(levels) - min(levels))),
        "The pieces share one style.",
        "The pieces mix very different styles.",
    )


def _weather(garments: Sequence[GarmentInfo], context: ScoringContext) -> Factor | None:
    weather = context.weather
    if weather is None:
        return None
    wet = weather.condition.upper() in WET_CONDITIONS
    wants_layer = weather.temp_c <= COLD_C or wet
    avoids_layer = weather.temp_c >= HOT_C and not wet
    has_layer = any(g.category == OUTERWEAR for g in garments)
    if wants_layer:
        return Factor(
            WEIGHT_WEATHER, 1.0 if has_layer else 0.3, "A layer covers the weather.", "No layer for the weather."
        )
    if avoids_layer:
        return Factor(
            WEIGHT_WEATHER, 0.3 if has_layer else 1.0, "Light enough for the heat.", "Too many layers for the heat."
        )
    return None


def _season(garments: Sequence[GarmentInfo], context: ScoringContext) -> Factor | None:
    if context.weather is None:
        return None
    suited = next((s for limit, s in SEASONS_BY_TEMPERATURE if context.weather.temp_c <= limit), HOT_SEASONS)
    seasoned = [g for g in garments if g.seasons]
    if not seasoned:
        return None
    fitting = sum(1 for g in seasoned if ALL_SEASON in g.seasons or suited.intersection(g.seasons))
    return Factor(
        WEIGHT_SEASON,
        fitting / len(seasoned),
        "The pieces suit the season.",
        "Some pieces are for another season.",
    )


def _preferred_styles(garments: Sequence[GarmentInfo], context: ScoringContext) -> Factor | None:
    preferred = set(context.preferences.preferred_styles)
    styled = [g for g in garments if g.style]
    if not preferred or not styled:
        return None
    return Factor(
        WEIGHT_PREFERRED_STYLES,
        sum(1 for g in styled if g.style in preferred) / len(styled),
        "It matches the styles you like.",
        "It is outside the styles you like.",
    )


def _disliked_colours(garments: Sequence[GarmentInfo], context: ScoringContext) -> Factor | None:
    disliked = [c for text in context.preferences.disliked_colors if (c := colour.parse_colour(text))]
    worn = [c for g in garments if (c := colour.parse_colour(g.primary_color))]
    if not disliked or not worn:
        return None
    clashing = sum(1 for c in worn if any(colour.is_close(c, d) for d in disliked))
    return Factor(
        WEIGHT_DISLIKED_COLOURS,
        1 - clashing / len(worn),
        "It avoids colours you dislike.",
        "It has a colour you dislike.",
    )


def _not_repeated(garments: Sequence[GarmentInfo], context: ScoringContext) -> Factor | None:
    if not context.recent_outfits:
        return None
    ids = {g.id for g in garments}
    overlap = max(len(ids & set(o.garment_ids)) / len(ids | set(o.garment_ids)) for o in context.recent_outfits)
    return Factor(
        WEIGHT_NOT_REPEATED,
        1 - overlap,
        "A fresh look, not worn lately.",
        "Close to something you wore recently.",
    )


def _under_worn(garments: Sequence[GarmentInfo]) -> Factor:
    freshness = sum(0.5 ** (g.wear_count / UNDER_WORN_HALF_LIFE) for g in garments) / len(garments)
    return Factor(
        WEIGHT_UNDER_WORN,
        freshness,
        "It puts rarely worn pieces to use.",
        "It leans on pieces you wear a lot.",
    )


def _favourite(garments: Sequence[GarmentInfo]) -> Factor | None:
    # A favourite lifts the score; having none costs nothing.
    if not any(g.is_favorite for g in garments):
        return None
    return Factor(WEIGHT_FAVOURITE, 1.0, "It includes a favourite.", "")


def _reasons(factors: Sequence[Factor]) -> tuple[str, ...]:
    """The most decisive factors, strongest first: what a score says for or against the look."""
    decisive = sorted(factors, key=lambda f: f.weight * abs(f.score - 0.5), reverse=True)
    said = [
        f.good if f.score >= STRONG_SCORE else f.bad
        for f in decisive
        if f.score >= STRONG_SCORE or f.score <= WEAK_SCORE
    ]
    return tuple(said[:MAX_REASONS])


class RuleScorer:
    model_version = MODEL_VERSION

    async def score(self, garments: Sequence[GarmentInfo], context: ScoringContext) -> OutfitScore:
        candidates = (
            _colour_harmony(garments),
            _occasion(garments, context),
            _style_coherence(garments),
            _weather(garments, context),
            _season(garments, context),
            _preferred_styles(garments, context),
            _disliked_colours(garments, context),
            _not_repeated(garments, context),
            _under_worn(garments),
            _favourite(garments),
        )
        factors = [f for f in candidates if f is not None]
        total = sum(f.weight for f in factors)
        value = sum(f.weight * f.score for f in factors) / total
        return OutfitScore(value=_clamp(value), reasons=_reasons(factors))
