"""Outbound port — what the detect_clothing usecase calls out to.
Real adapters: adapters/claude/, adapters/fashionclip/ (Phase 2)."""
from typing import Protocol


class ClothingClassifierPort(Protocol):
    async def classify(self, image_bytes: bytes) -> dict:
        """Returns {"category": ..., "color": ..., "style": ..., "confidence": ...}"""
        ...
