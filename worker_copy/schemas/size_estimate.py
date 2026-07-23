"""worker/schemas/size_estimate.py — POST /estimate-size shapes. Phase 2."""
from pydantic import BaseModel


class EstimateSizeRequest(BaseModel):
    measurements: dict[str, float]
    vendor_size_chart_id: str


class EstimateSizeResponse(BaseModel):
    recommended_size: str
    confidence: float
