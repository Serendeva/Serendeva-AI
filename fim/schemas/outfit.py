"""fim/schemas/outfit.py — POST /suggest-outfit shapes.

These mirror what the worker knows about a wardrobe, in the FIM's own types: `fim/` never imports `worker/`,
so the worker's in-process adapter maps its port types onto these (worker/adapters/fim_client/).
"""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class GarmentInfo(BaseModel, frozen=True):
    """One wardrobe piece as the scorer sees it. `category` is one of the contract's garment categories."""

    id: str
    category: str
    style: str | None = None
    seasons: tuple[str, ...] = ()
    primary_color: str | None = None  # "#RRGGBB"
    wear_count: int = 0
    last_worn_at: datetime | None = None
    is_favorite: bool = False


class PreferencesInfo(BaseModel, frozen=True):
    preferred_styles: tuple[str, ...] = ()
    disliked_colors: tuple[str, ...] = ()  # "#RRGGBB"


class RecentOutfitInfo(BaseModel, frozen=True):
    garment_ids: tuple[str, ...]
    worn_at: datetime | None = None


class WeatherInfo(BaseModel, frozen=True):
    temp_c: float
    condition: str
    is_daytime: bool


class OutfitSuggestRequest(BaseModel):
    user_id: str
    garments: list[GarmentInfo]
    preferences: PreferencesInfo = Field(default_factory=PreferencesInfo)
    recent_outfits: list[RecentOutfitInfo] = Field(default_factory=list)
    occasion: str | None = None  # a contract occasion, for example "WORK"
    weather: WeatherInfo | None = None
    max_results: int = Field(default=5, ge=1)


class OutfitCombo(BaseModel):
    item_ids: list[str]
    score: float  # 0 to 1
    reasoning: str


class OutfitSuggestResponse(BaseModel):
    suggestions: list[OutfitCombo]
    model_version: str
