"""Inbound port for /generate-garment-mesh. Phase 2."""
from typing import Protocol

from worker.schemas.garment_mesh import GenerateMeshRequest, GenerateMeshResponse


class GenerateGarmentMeshPort(Protocol):
    async def execute(self, request: GenerateMeshRequest) -> GenerateMeshResponse: ...
