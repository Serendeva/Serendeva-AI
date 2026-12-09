"""POST /detect-clothing — 2-4 seconds. Stays this shape across all 3 phases;
only the classifier adapter behind the port changes."""
from fastapi import APIRouter, Depends, HTTPException

from shared.exceptions import SerendevaException
from worker.dependencies.clothing import get_detect_clothing_usecase
from worker.ports.inbound.detect_clothing_port import DetectClothingPort
from worker.schemas.clothing import ClothingDetectRequest, ClothingDetectResponse

router = APIRouter(prefix="/detect-clothing", tags=["clothing"])


@router.post("", response_model=ClothingDetectResponse)
async def detect_clothing(
    request: ClothingDetectRequest,
    usecase: DetectClothingPort = Depends(get_detect_clothing_usecase),
) -> ClothingDetectResponse:
    try:
        return await usecase.execute(request)
    except SerendevaException as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
