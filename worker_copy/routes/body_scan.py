"""POST /scan-body — 10-15 seconds."""
from fastapi import APIRouter, Depends, HTTPException
from worker.schemas.body_scan import BodyScanRequest, BodyScanResponse
from worker.usecases.scan_body import ScanBodyUseCase
from worker.dependencies.body_scan import get_scan_body_usecase
from shared.exceptions import SerendevaException

router = APIRouter(prefix="/scan-body", tags=["body-scan"])


@router.post("", response_model=BodyScanResponse)
async def scan_body(
    request: BodyScanRequest,
    usecase: ScanBodyUseCase = Depends(get_scan_body_usecase),
) -> BodyScanResponse:
    try:
        return await usecase.execute(request)
    except SerendevaException as e:
        raise HTTPException(status_code=400, detail=str(e))
