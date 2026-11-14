"""Outbound port — what the suggest_outfit use case calls out to.
Real adapters: adapters/rule_based/ (Phase 1), adapters/polyvore_gnn/ (Phase 2)."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from fim.schemas.outfit import GarmentInfo, PreferencesInfo, RecentOutfitInfo, WeatherInfo


@dataclass(frozen=True)
class ScoringContext:
    """What a look is judged against besides its own pieces."""

    occasion: str | None = None
    weather: WeatherInfo | None = None
    preferences: PreferencesInfo = PreferencesInfo()
    recent_outfits: tuple[RecentOutfitInfo, ...] = ()


@dataclass(frozen=True)
class OutfitScore:
    value: float  # 0 to 1, higher is better
    reasons: tuple[str, ...] = ()  # the factors that moved the score, in plain words, strongest first


class OutfitScorerPort(Protocol):
    model_version: str
    """Reported to the platform with every result, so a score can be traced to the scorer that made it."""

    async def score(self, garments: Sequence[GarmentInfo], context: ScoringContext) -> OutfitScore:
        """How good `garments` are as one outfit, for this context."""
        ...
