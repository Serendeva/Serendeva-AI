"""Fake BodyFitterPort implementation."""


class MockBodyFitter:
    async def fit(self, landmarks: dict) -> dict:
        return {
            "avatar_mesh_url": "https://r2.example/mock-avatar.glb",
            "measurements": {"chest": 96.5, "waist": 82.0, "hip": 98.0},
        }
