"""Small builders for FIM tests."""
from __future__ import annotations

from fim.schemas.outfit import GarmentInfo


def garment(garment_id: str, category: str, **overrides: object) -> GarmentInfo:
    return GarmentInfo(id=garment_id, category=category, **overrides)


def many(prefix: str, category: str, count: int) -> list[GarmentInfo]:
    return [garment(f"{prefix}{i}", category) for i in range(count)]
