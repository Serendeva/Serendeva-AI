"""Fake ClothingClassifierPort implementation — unblocks route/usecase testing."""


from typing import Any


class MockClassifier:
    async def classify(self, image_bytes: bytes) -> dict[str, Any]:
        return {"category": "shirt", "color": "navy", "style": "casual", "confidence": 0.9}
