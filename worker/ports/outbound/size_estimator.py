"""Outbound port — what estimate_size usecase calls out to. Phase 2.

LEGACY (pre-contract): returns untyped dictionaries; used only by ``worker/usecases/estimate_size.py`` behind the
DEBUG_ROUTES_ENABLED routes. Do not use it for a queue handler; no contract job type needs it.
"""
from collections.abc import Mapping
from typing import Any, Protocol


class SizeEstimatorPort(Protocol):
    async def estimate(
        self, measurements: Mapping[str, float], vendor_size_chart_id: str
    ) -> dict[str, Any]:
        """Returns {"recommended_size": ..., "confidence": ...}"""
        ...
