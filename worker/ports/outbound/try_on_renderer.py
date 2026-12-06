"""Outbound port — dress the avatar in an outfit (`avatar:render-try-on`).

The inputs are exactly the assets the payload points at (the avatar's ``.glb`` and, per item, the
processed cut-out and an optional 3D mesh); the outputs are exactly what the contract's result names
(``preview.webp``, optional ``scene.glb`` and ``thumb.webp``, a ``modelVersion``). The handler reads and
writes R2 and measures ``durationMs`` and ``fileSizeBytes``. A hosted renderer receives these bytes only
through its adapter, and only the minimum: no ids, no keys.
"""
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class TryOnGarment:
    category: str  # the contract's GarmentCategory name
    cutout_png: bytes | None  # the garment's processed image; None for a catalog item with only a mesh
    mesh_glb: bytes | None
    texture: bytes | None


@dataclass(frozen=True)
class TryOnRequest:
    avatar_glb: bytes
    garments: tuple[TryOnGarment, ...]  # in the order the payload lists them
    output: str  # the contract's options.output: "PREVIEW", "SCENE" or "BOTH"
    pose: str  # the contract's options.pose: "FRONT_STANDING" or "THREE_QUARTER_STANDING"


@dataclass(frozen=True)
class TryOnRender:
    preview_webp: bytes
    scene_glb: bytes | None  # None when output is PREVIEW or no 3D scene could be made
    thumbnail_webp: bytes | None
    model_version: str  # provider + version, reported to the platform for explainability


class TryOnRendererPort(Protocol):
    async def render(self, request: TryOnRequest) -> TryOnRender:
        """Render the outfit on the avatar. Transient provider failures (timeout, 5xx) propagate."""
        ...
