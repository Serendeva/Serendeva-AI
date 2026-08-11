"""Outbound port — what generate_garment_mesh usecase calls out to. Phase 2."""
from typing import Protocol


class GarmentMeshGeneratorPort(Protocol):
    async def generate(self, image_bytes: bytes, category: str) -> dict:
        """Returns {"mesh_url": ..., "format": "glb", "polygon_count": ...}"""
        ...
