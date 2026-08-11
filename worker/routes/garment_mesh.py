"""POST /generate-garment-mesh — Phase 2, called lazily by NestJS."""
from fastapi import APIRouter, Depends, HTTPException
from worker.schemas.garment_mesh import GenerateMeshRequest, GenerateMeshResponse
from worker.ports.inbound.generate_garment_mesh_port import GenerateGarmentMeshPort
from worker.dependencies.garment_mesh import get_generate_garment_mesh_usecase
from shared.exceptions import SerendevaException

router = APIRouter(prefix="/generate-garment-mesh", tags=["garment-mesh"])


@router.post("", response_model=GenerateMeshResponse)
async def generate_garment_mesh(
    request: GenerateMeshRequest,
    usecase: GenerateGarmentMeshPort = Depends(get_generate_garment_mesh_usecase),
) -> GenerateMeshResponse:
    try:
        return await usecase.execute(request)
    except SerendevaException as e:
        raise HTTPException(status_code=400, detail=str(e))
