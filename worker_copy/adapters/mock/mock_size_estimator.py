"""Fake SizeEstimatorPort implementation. Phase 2."""


class MockSizeEstimator:
    async def estimate(self, measurements: dict, vendor_size_chart_id: str) -> dict:
        return {"recommended_size": "M", "confidence": 0.82}
