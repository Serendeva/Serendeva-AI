"""Outbound port — separate a garment from its background (`garment:process`).

Plain bytes in and out: no URLs, keys or contract models cross this boundary.
"""
from typing import Protocol


class BackgroundRemoverPort(Protocol):
    async def remove_background(self, image: bytes) -> bytes:
        """Return a PNG with a transparent background and the garment as the only subject.

        Raises BackgroundRemovalError when no garment can be isolated (empty cut-out, unreadable
        image). Transient provider failures (timeout, 5xx) propagate as ordinary exceptions so the
        dispatcher retries them.
        """
        ...
