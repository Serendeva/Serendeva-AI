"""Outbound port — how the worker asks the FIM to recommend outfits.

Plain values only: no contract models, no HTTP. The handler narrows the job's snapshot into a
`RecommendationRequest`; an adapter (adapters/fim_client/: in_process now, http when the FIM runs as its own
service) maps it onto whatever the FIM takes.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True)
class GarmentSnapshot:
    """One READY wardrobe piece. `category` is one of the contract's garment categories."""

    id: str
    category: str
    style: str | None = None
    seasons: tuple[str, ...] = ()
    primary_color: str | None = None  # "#RRGGBB"
    wear_count: int = 0
    last_worn_at: datetime | None = None
    is_favorite: bool = False


@dataclass(frozen=True)
class StylePreferences:
    preferred_styles: tuple[str, ...] = ()
    disliked_colors: tuple[str, ...] = ()  # "#RRGGBB"


@dataclass(frozen=True)
class RecentOutfit:
    """An outfit worn in the recent past, for non-repetition."""

    garment_ids: tuple[str, ...]
    worn_at: datetime | None = None


@dataclass(frozen=True)
class WeatherSnapshot:
    temp_c: float
    condition: str
    is_daytime: bool


@dataclass(frozen=True)
class RecommendationRequest:
    user_id: str
    garments: tuple[GarmentSnapshot, ...]
    max_results: int
    occasion: str | None = None  # a contract occasion, for example "WORK"
    weather: WeatherSnapshot | None = None
    preferences: StylePreferences = field(default_factory=StylePreferences)
    recent_outfits: tuple[RecentOutfit, ...] = ()


@dataclass(frozen=True)
class RankedOutfit:
    garment_ids: tuple[str, ...]
    score: float  # 0 to 1
    reasoning: str


class OutfitRecommenderPort(Protocol):
    @property
    def model_version(self) -> str:
        """The scorer behind the recommendations, reported to the platform with every result (SRS NFR-28)."""
        ...

    async def recommend(self, request: RecommendationRequest) -> tuple[RankedOutfit, ...]:
        """Best outfits for the wardrobe, best first, at most `request.max_results`.

        Raises `EmptyWardrobeError` when there is nothing to build from. Only ids from `request.garments`
        may appear in the result.
        """
        ...
