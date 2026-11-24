"""Outbound port — what estimate_size usecase calls out to. Phase 2.

LEGACY (pre-contract): returns untyped dicts; used only by ``worker/usecases/estimate_size.py`` behind the DEBUG_ROUTES_ENABLED routes. Do not use it for a queue handler: no contract job type needs it.
"""
from typing import Protocol


class SizeEstimatorPort(Protocol):
    async def estimate(self, measurements: dict, vendor_size_chart_id: str) -> dict:
        """Returns {"recommended_size": ..., "confidence": ...}"""
        ...
