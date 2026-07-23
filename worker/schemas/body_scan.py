"""worker/schemas/body_scan.py — POST /scan-body shapes."""
from pydantic import BaseModel


class BodyScanRequest(BaseModel):
    image_urls: list[str]   # multiple angles: front, side, back


class BodyScanResponse(BaseModel):
    avatar_mesh_url: str
    measurements: dict[str, float]   # e.g. {"chest": 96.5, "waist": 82.0}
