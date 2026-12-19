"""Fake GarmentMeshGeneratorPort implementation. Phase 2."""


from typing import Any


class MockMeshGenerator:
    async def generate(self, image_bytes: bytes, category: str) -> dict[str, Any]:
        return {"mesh_url": "https://r2.example/mock-mesh.glb", "format": "glb", "polygon_count": 5000}
