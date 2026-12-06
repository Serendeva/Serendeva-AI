"""worker/schemas/garment_mesh.py — POST /generate-garment-mesh shapes. Phase 2."""
from pydantic import BaseModel


class GenerateMeshRequest(BaseModel):
    image_url: str
    category: str


class GenerateMeshResponse(BaseModel):
    mesh_url: str
    format: str = "glb"
    polygon_count: int | None = None
