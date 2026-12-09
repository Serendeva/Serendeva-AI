"""Fake BodyLandmarkDetectorPort implementation."""


from typing import Any


class MockLandmarkDetector:
    async def detect(self, image_bytes_list: list[bytes]) -> dict[str, Any]:
        return {"shoulder_left": [0.1, 0.2], "shoulder_right": [0.9, 0.2], "hip_left": [0.15, 0.6]}
