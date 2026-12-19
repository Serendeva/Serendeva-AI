"""Outbound port — what generate_garment_mesh usecase calls out to. Phase 2.

LEGACY (pre-contract): returns untyped dictionaries. It is used only by
``worker/usecases/generate_garment_mesh.py`` behind the DEBUG_ROUTES_ENABLED routes. Do not use it for queue handlers;
use ``garment_3d_generator.Garment3dGeneratorPort``.
"""
from typing import Any, Protocol


class GarmentMeshGeneratorPort(Protocol):
    async def generate(self, image_bytes: bytes, category: str) -> dict[str, Any]:
        """Returns {"mesh_url": ..., "format": "glb", "polygon_count": ...}"""
        ...
