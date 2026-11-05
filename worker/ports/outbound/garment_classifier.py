"""Outbound port — describe a garment from its cut-out (`garment:process`).

Replaces the pre-contract ``ClothingClassifierPort``, which returned an untyped dict. Colours are not
part of this port: the handler computes them from pixels, so a model cannot invent a hex code.
"""
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class GarmentClassification:
    """What a model says about one garment. ``category`` and ``style`` are the contract's enum names."""

    category: str
    style: str | None
    fabric: str | None
    tags: tuple[str, ...]
    confidence: float  # 0-1; a low value is still a success (the platform decides whether to trust it)


class GarmentClassifierPort(Protocol):
    async def classify(self, cutout_png: bytes) -> GarmentClassification:
        """Classify a background-free garment image.

        Raises ClassificationFailedError when the model returns nothing usable. Transient provider
        failures (timeout, 5xx, rate limit) propagate as ordinary exceptions so the dispatcher retries.
        """
        ...
