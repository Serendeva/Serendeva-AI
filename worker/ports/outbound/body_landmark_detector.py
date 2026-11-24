"""Outbound port — MediaPipe landmark detection step of /scan-body.

LEGACY (pre-contract): returns untyped dicts; used only by ``worker/usecases/scan_body.py`` behind the DEBUG_ROUTES_ENABLED routes. Do not use it for a queue handler: for a job handler use ``body_measurement_estimator.BodyMeasurementEstimatorPort``.
"""
from typing import Protocol


class BodyLandmarkDetectorPort(Protocol):
    async def detect(self, image_bytes_list: list[bytes]) -> dict:
        """Returns landmark coordinates keyed by body point name."""
        ...
