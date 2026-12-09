"""Fake BodyFitterPort implementation."""


from collections.abc import Mapping
from typing import Any


class MockBodyFitter:
    async def fit(self, landmarks: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "avatar_mesh_url": "https://r2.example/mock-avatar.glb",
            "measurements": {"chest": 96.5, "waist": 82.0, "hip": 98.0},
        }
