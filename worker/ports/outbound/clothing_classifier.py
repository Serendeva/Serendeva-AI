"""Outbound port — what the detect_clothing usecase calls out to.
Real adapters: adapters/claude/, adapters/fashionclip/ (Phase 2).

LEGACY (pre-contract): returns untyped dictionaries; used only by ``worker/usecases/detect_clothing.py`` behind the
DEBUG_ROUTES_ENABLED routes. Do not use it for a queue handler; use ``garment_classifier.GarmentClassifierPort``.
"""
from typing import Any, Protocol


class ClothingClassifierPort(Protocol):
    async def classify(self, image_bytes: bytes) -> dict[str, Any]:
        """Returns {"category": ..., "color": ..., "style": ..., "confidence": ...}"""
        ...
