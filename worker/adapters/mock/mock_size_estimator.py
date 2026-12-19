"""Fake SizeEstimatorPort implementation. Phase 2."""


from collections.abc import Mapping
from typing import Any


class MockSizeEstimator:
    async def estimate(
        self, measurements: Mapping[str, float], vendor_size_chart_id: str
    ) -> dict[str, Any]:
        return {"recommended_size": "M", "confidence": 0.82}
