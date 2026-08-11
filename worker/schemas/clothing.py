"""worker/schemas/clothing.py — POST /detect-clothing shapes."""
from pydantic import BaseModel


class ClothingDetectRequest(BaseModel):
    image_url: str


class ClothingDetectResponse(BaseModel):
    category: str
    color: str
    style: str
    confidence: float
