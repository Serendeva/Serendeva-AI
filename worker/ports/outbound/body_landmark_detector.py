"""Outbound port — MediaPipe landmark detection step of /scan-body.

LEGACY (pre-contract): returns untyped dictionaries; used only by ``worker/usecases/scan_body.py`` behind the
DEBUG_ROUTES_ENABLED routes. Do not use it for a queue handler; use
``body_measurement_estimator.BodyMeasurementEstimatorPort``.
"""
from typing import Any, Protocol


class BodyLandmarkDetectorPort(Protocol):
    async def detect(self, image_bytes_list: list[bytes]) -> dict[str, Any]:
        """Returns landmark coordinates keyed by body point name."""
        ...
