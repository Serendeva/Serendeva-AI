"""BodyMeshBuilderPort backed by the procedural mannequin (``body_shape.py``), exported as a ``.glb``."""

from __future__ import annotations

import re
from collections.abc import Mapping

import trimesh
from trimesh.visual.material import PBRMaterial

from shared.exceptions import BodyFittingError
from worker.adapters.mannequin.body_shape import build_geometry, resolve_shape
from worker.ports.outbound.body_mesh_builder import BodyMesh
from worker.utils.blocking import run_blocking

# A neutral mid skin tone for a user who did not choose one; the avatar is a mannequin, not a guess about the user.
DEFAULT_SKIN_TONE = "#C8A98B"
_HEX_COLOUR = re.compile(r"#[0-9A-Fa-f]{6}")
_ROUGHNESS = 0.85  # matte, like a shop mannequin
_TIMEOUT_S = 20.0  # building takes well under a second; this only stops a stuck call from holding the job


def skin_rgba(skin_tone: str | None) -> tuple[int, int, int, int]:
    """``#RRGGBB`` (or None, or anything else) as an opaque colour; a bad value falls back to the default."""
    colour = skin_tone if skin_tone is not None and _HEX_COLOUR.fullmatch(skin_tone) else DEFAULT_SKIN_TONE
    return int(colour[1:3], 16), int(colour[3:5], 16), int(colour[5:7], 16), 255


class MannequinMeshBuilder:
    """Measurements to a ``.glb`` in well under a second on the CPU. Deterministic: same input, same bytes."""

    async def build(self, measurements: Mapping[str, float], *, skin_tone: str | None) -> BodyMesh:
        return await run_blocking(self._build, dict(measurements), skin_tone, timeout_s=_TIMEOUT_S)

    @staticmethod
    def _build(measurements: dict[str, float], skin_tone: str | None) -> BodyMesh:
        geometry = build_geometry(resolve_shape(measurements))  # BodyFittingError for a value with no meaning
        try:
            mesh = trimesh.Trimesh(vertices=geometry.vertices, faces=geometry.faces, process=False)
            if not mesh.is_watertight or mesh.volume <= 0:  # the parts are closed by construction; check it anyway
                raise BodyFittingError("The body mesh is not a closed surface")
            material = PBRMaterial(  # type: ignore[no-untyped-call]
                baseColorFactor=list(skin_rgba(skin_tone)), metallicFactor=0.0, roughnessFactor=_ROUGHNESS
            )
            mesh.visual = trimesh.visual.TextureVisuals(material=material)  # type: ignore[no-untyped-call]
            exported = mesh.export(file_type="glb")
            if not isinstance(exported, bytes):
                raise BodyFittingError("The body mesh could not be exported")
            glb = exported
        except BodyFittingError:
            raise
        except Exception:  # noqa: BLE001 - whatever the exporter raises, the job's answer is the same
            raise BodyFittingError("The body mesh could not be exported") from None
        return BodyMesh(glb=glb, poly_count=len(geometry.faces))
