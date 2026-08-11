"""Outbound port — MediaPipe landmark detection step of /scan-body."""
from typing import Protocol


class BodyLandmarkDetectorPort(Protocol):
    async def detect(self, image_bytes_list: list[bytes]) -> dict:
        """Returns landmark coordinates keyed by body point name."""
        ...
