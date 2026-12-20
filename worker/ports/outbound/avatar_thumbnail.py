"""Outbound port: draw the avatar's thumbnail from its finished mesh (`avatar:generate`).

How it is drawn is the adapter's business (the Phase 1 one projects the mesh with numpy and paints it with Pillow: no
GPU, free, and the same mesh always gives the same picture). The port takes the ``.glb`` bytes the mesh builder
produced, so the picture is always of what will actually be stored.
"""

from typing import Protocol


class AvatarThumbnailPort(Protocol):
    async def render(self, glb: bytes) -> bytes:
        """WebP bytes of the avatar seen from the front. Raises BodyFittingError if the mesh cannot be drawn."""
        ...
