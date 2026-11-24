"""Outbound port — build the avatar's body mesh from measurements (`avatar:generate`).

Replaces the pre-contract ``BodyFitterPort``, which returned a URL. This one returns the ``.glb`` bytes;
the handler writes them to the avatar's folder (last, as the commit point) and reports ``polyCount`` and
``fileSizeBytes``. Which method builds the mesh (a parametric template now, SMPL-X later) is an adapter
choice and still an open owner decision (HANDLER_GUIDE.md §5.3). The thumbnail is not part of this port:
how it is rendered is not decided yet.
"""
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class BodyMesh:
    glb: bytes
    poly_count: int


class BodyMeshBuilderPort(Protocol):
    async def build(self, measurements: Mapping[str, float], *, skin_tone: str | None) -> BodyMesh:
        """Build a mesh scaled to ``measurements``.

        Keys are the contract's measurement names (``heightCm``, ``chestCm``, ...). The platform sends only
        the ones it has, so any of them may be missing. ``skin_tone`` is a ``#RRGGBB`` hex or None.
        Raises BodyFittingError when no usable mesh can be built.
        """
        ...
