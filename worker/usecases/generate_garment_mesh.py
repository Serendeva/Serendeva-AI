"""worker/usecases/generate_garment_mesh.py — satisfies GenerateGarmentMeshPort. Phase 2."""
from worker.ports.outbound.garment_mesh_generator import GarmentMeshGeneratorPort
from worker.schemas.garment_mesh import GenerateMeshRequest, GenerateMeshResponse
from shared.logger import setup_logger

logger = setup_logger(__name__)


class GenerateGarmentMeshUseCase:
    def __init__(self, generator: GarmentMeshGeneratorPort):
        self.generator = generator

    async def execute(self, request: GenerateMeshRequest) -> GenerateMeshResponse:
        image_bytes = b""  # TODO: fetch from request.image_url
        result = await self.generator.generate(image_bytes, request.category)
        return GenerateMeshResponse(**result)
