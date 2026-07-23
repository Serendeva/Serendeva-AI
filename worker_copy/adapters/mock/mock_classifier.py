"""Fake ClothingClassifierPort implementation — unblocks route/usecase testing."""


class MockClassifier:
    async def classify(self, image_bytes: bytes) -> dict:
        return {"category": "shirt", "color": "navy", "style": "casual", "confidence": 0.9}
