"""Fake GarmentMeshGeneratorPort implementation. Phase 2."""


class MockMeshGenerator:
    async def generate(self, image_bytes: bytes, category: str) -> dict:
        return {"mesh_url": "https://r2.example/mock-mesh.glb", "format": "glb", "polygon_count": 5000}
