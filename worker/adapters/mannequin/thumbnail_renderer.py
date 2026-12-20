"""AvatarThumbnailPort: a front view of the avatar, projected with numpy and painted with Pillow.

No GPU and no rendering library: the mesh is projected straight along the depth axis (an orthographic front view),
its faces are painted from the back to the front with a flat light, drawn at twice the size and shrunk for smooth
edges, and saved as WebP. Deterministic, so a re-run of a job writes the same picture.
"""

from __future__ import annotations

import io

import numpy as np
import trimesh
from PIL import Image, ImageDraw

from shared.exceptions import BodyFittingError
from worker.adapters.mannequin.mannequin_mesh_builder import DEFAULT_SKIN_TONE, skin_rgba
from worker.utils.blocking import run_blocking

WIDTH, HEIGHT = 384, 512  # the stored thumbnail (3:4, like a portrait card)
_SUPERSAMPLE = 2
_MARGIN = 0.06  # empty border, as a fraction of the picture
_BACKGROUND = (238, 236, 232)
_LIGHT = np.array([0.35, 0.45, 0.82])  # from the front, a little from above and from the left
_AMBIENT = 0.38
_WEBP_QUALITY = 85
_TIMEOUT_S = 20.0


class MannequinThumbnailRenderer:
    async def render(self, glb: bytes) -> bytes:
        return await run_blocking(self._render, glb, timeout_s=_TIMEOUT_S)

    @staticmethod
    def _render(glb: bytes) -> bytes:
        try:
            mesh = trimesh.load(io.BytesIO(glb), file_type="glb", force="mesh")
            if not isinstance(mesh, trimesh.Trimesh):
                raise ValueError("not a mesh")  # noqa: TRY004
            vertices = np.asarray(mesh.vertices, dtype=np.float64)
            faces = np.asarray(mesh.faces, dtype=np.int64)
            if len(vertices) == 0 or len(faces) == 0:
                raise ValueError("empty mesh")
            base = getattr(getattr(mesh.visual, "material", None), "baseColorFactor", None)
            colour = np.array(base[:3] if base is not None else skin_rgba(DEFAULT_SKIN_TONE)[:3], dtype=np.float64)
        except Exception:  # noqa: BLE001 - an unreadable mesh is a mesh failure
            raise BodyFittingError("The avatar mesh could not be drawn") from None

        scale_w, scale_h = WIDTH * _SUPERSAMPLE, HEIGHT * _SUPERSAMPLE
        low, high = vertices.min(axis=0), vertices.max(axis=0)
        span = high - low
        fit = (1 - 2 * _MARGIN) * min(scale_w / max(span[0], 1e-9), scale_h / max(span[1], 1e-9))
        x = scale_w / 2 + (vertices[:, 0] - (low[0] + high[0]) / 2) * fit
        y = scale_h * (1 - _MARGIN) - (vertices[:, 1] - low[1]) * fit  # the feet sit on the bottom margin
        points = np.stack([x, y], axis=1)

        corners = vertices[faces]
        normals = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
        lengths = np.linalg.norm(normals, axis=1, keepdims=True)
        normals = normals / np.where(lengths == 0, 1, lengths)
        facing = normals[:, 2] > 0  # back faces are hidden behind the front ones in a closed mesh
        light = np.clip(normals @ (_LIGHT / np.linalg.norm(_LIGHT)), 0, 1)
        shade = np.clip(_AMBIENT + (1 - _AMBIENT) * light, 0, 1)
        depth = corners[:, :, 2].mean(axis=1)

        canvas = Image.new("RGB", (scale_w, scale_h), _BACKGROUND)
        draw = ImageDraw.Draw(canvas)
        for index in np.argsort(depth):  # far to near
            if not facing[index]:
                continue
            fill = tuple(int(c) for c in np.clip(colour * shade[index], 0, 255))
            draw.polygon([tuple(points[v]) for v in faces[index]], fill=fill, outline=fill)
        picture = canvas.resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS)
        out = io.BytesIO()
        picture.save(out, format="WEBP", quality=_WEBP_QUALITY, method=4)
        return out.getvalue()
