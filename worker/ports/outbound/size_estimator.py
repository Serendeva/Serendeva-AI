"""Outbound port — what estimate_size usecase calls out to. Phase 2."""
from typing import Protocol


class SizeEstimatorPort(Protocol):
    async def estimate(self, measurements: dict, vendor_size_chart_id: str) -> dict:
        """Returns {"recommended_size": ..., "confidence": ...}"""
        ...
