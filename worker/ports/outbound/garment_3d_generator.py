"""Outbound port — turn a garment cut-out into a 3D mesh (`garment:generate-3d`, and the optional 3D
asset of `catalog:process`).

Replaces the pre-contract ``GarmentMeshGeneratorPort``, which returned a URL. Bytes in, bytes out: the
handler writes ``model.glb`` and ``texture.jpg`` and reports ``polyCount`` and ``fileSizeBytes``. No
platform code enqueues `garment:generate-3d` today; the contract fixes the shape, nothing fixes the
provider. The ``model-thumb.webp`` rendering is not part of this port: it is not decided yet.
"""
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class GarmentMesh:
    glb: bytes
    texture_jpg: bytes
    poly_count: int


class Garment3dGeneratorPort(Protocol):
    async def generate(self, cutout_png: bytes, *, length_cm: float, width_cm: float) -> GarmentMesh:
        """Build a mesh of the garment at its real size. Transient provider failures propagate."""
        ...
