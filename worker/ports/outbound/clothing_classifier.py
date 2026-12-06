"""Outbound port — what the detect_clothing usecase calls out to.
Real adapters: adapters/claude/, adapters/fashionclip/ (Phase 2).

LEGACY (pre-contract): returns untyped dicts; used only by ``worker/usecases/detect_clothing.py`` behind the DEBUG_ROUTES_ENABLED routes. Do not use it for a queue handler: for a job handler use ``garment_classifier.GarmentClassifierPort``.
"""
from typing import Protocol


class ClothingClassifierPort(Protocol):
    async def classify(self, image_bytes: bytes) -> dict:
        """Returns {"category": ..., "color": ..., "style": ..., "confidence": ...}"""
        ...
