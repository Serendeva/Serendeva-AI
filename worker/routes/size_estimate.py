"""POST /estimate-size — Phase 2."""
from fastapi import APIRouter, Depends, HTTPException
from worker.schemas.size_estimate import EstimateSizeRequest, EstimateSizeResponse
from worker.ports.inbound.estimate_size_port import EstimateSizePort
from worker.dependencies.size_estimate import get_estimate_size_usecase
from shared.exceptions import SerendevaException

router = APIRouter(prefix="/estimate-size", tags=["size-estimate"])


@router.post("", response_model=EstimateSizeResponse)
async def estimate_size(
    request: EstimateSizeRequest,
    usecase: EstimateSizePort = Depends(get_estimate_size_usecase),
) -> EstimateSizeResponse:
    try:
        return await usecase.execute(request)
    except SerendevaException as e:
        raise HTTPException(status_code=400, detail=str(e))
