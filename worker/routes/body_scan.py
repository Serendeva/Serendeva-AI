"""POST /scan-body — 10-15 seconds."""
from fastapi import APIRouter, Depends, HTTPException

from shared.exceptions import SerendevaException
from worker.dependencies.body_scan import get_scan_body_usecase
from worker.ports.inbound.scan_body_port import ScanBodyPort
from worker.schemas.body_scan import BodyScanRequest, BodyScanResponse

router = APIRouter(prefix="/scan-body", tags=["body-scan"])


@router.post("", response_model=BodyScanResponse)
async def scan_body(
    request: BodyScanRequest,
    usecase: ScanBodyPort = Depends(get_scan_body_usecase),
) -> BodyScanResponse:
    try:
        return await usecase.execute(request)
    except SerendevaException as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
