"""Narrows an `outfit:recommend` payload into the typed request the recommender port takes.

The contract types `garments`, `user` and `recentOutfits` as open dictionaries (platform registry §3.6), so
every field is checked here. A field of the wrong type becomes "unknown" (None, empty, zero); it never raises.
A bad field must not turn into three useless BullMQ retries (see the unknown-category fix, f962c3b).
Only a garment with no usable id or a category outside the contract enum is dropped.
"""
from __future__ import annotations

from collections.abc import Collection, Mapping
from datetime import datetime
from typing import Any

from shared.contracts.generated import OutfitRecommendData
from worker.ports.outbound.outfit_recommender import (
    GarmentSnapshot,
    RecentOutfit,
    RecommendationRequest,
    StylePreferences,
    WeatherSnapshot,
)


def _text(value: Any) -> str | None:  # noqa: ANN401  (open JSON from the payload, narrowed on the next line)
    return value if isinstance(value, str) and value else None


def _texts(value: Any) -> tuple[str, ...]:  # noqa: ANN401
    if not isinstance(value, list):
        return ()
    return tuple(item for item in value if isinstance(item, str) and item)


def _count(value: Any) -> int:  # noqa: ANN401
    # bool is an int in Python; a flag is not a wear count.
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else 0


def _timestamp(value: Any) -> datetime | None:  # noqa: ANN401
    text = _text(value)
    if text is None:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None


def _garment(raw: Mapping[str, Any], categories: Collection[str]) -> GarmentSnapshot | None:
    garment_id, category = _text(raw.get("id")), raw.get("category")
    if garment_id is None or not isinstance(category, str) or category not in categories:
        return None
    return GarmentSnapshot(
        id=garment_id,
        category=category,
        style=_text(raw.get("style")),
        seasons=_texts(raw.get("season")),
        primary_color=_text(raw.get("primaryColor")),
        wear_count=_count(raw.get("wearCount")),
        last_worn_at=_timestamp(raw.get("lastWornAt")),
        is_favorite=raw.get("isFavorite") is True,
    )


def _preferences(user: Mapping[str, Any]) -> StylePreferences:
    raw = user.get("preferences")
    if not isinstance(raw, Mapping):
        return StylePreferences()
    return StylePreferences(
        preferred_styles=_texts(raw.get("preferredStyles")),
        disliked_colors=_texts(raw.get("dislikedColors")),
    )


def build_request(data: OutfitRecommendData, *, user_id: str, categories: Collection[str]) -> RecommendationRequest:
    """The typed request for `data`. `categories` are the garment categories the contract allows."""
    garments, seen = [], set()
    for raw in data.garments:
        garment = _garment(raw, categories)
        if garment is not None and garment.id not in seen:  # a repeated id would let one piece fill two slots
            seen.add(garment.id)
            garments.append(garment)

    recent = tuple(
        RecentOutfit(garment_ids=_texts(raw.get("garmentIds")), worn_at=_timestamp(raw.get("wornAt")))
        for raw in data.recent_outfits
    )
    weather = data.weather
    return RecommendationRequest(
        user_id=user_id,
        garments=tuple(garments),
        max_results=data.constraints.max_results,
        occasion=data.occasion,
        weather=WeatherSnapshot(weather.temp_c, weather.condition, weather.is_daytime) if weather else None,
        preferences=_preferences(data.user),
        recent_outfits=recent,
    )
