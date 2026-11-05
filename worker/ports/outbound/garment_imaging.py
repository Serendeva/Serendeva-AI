"""Outbound port — pixel work on a garment cut-out (`garment:process`): thumbnail and colours.

Kept separate from the classifier on purpose: colours are measured from pixels, never asked of a model,
so a model cannot invent a hex code. Plain bytes in, plain values out.

The real adapter (Pillow + scikit-learn K-Means, BL-101) must run its CPU work through
``worker.utils.blocking.run_blocking`` so the event loop stays free for BullMQ lock renewal.
"""
from typing import Protocol


class GarmentImagingPort(Protocol):
    async def dominant_colors(self, cutout_png: bytes) -> tuple[str, ...]:
        """Return the garment's dominant colours as ``#RRGGBB``, most dominant first.

        Transparent pixels (the removed background) are ignored. Returns an empty tuple when the
        cut-out has no visible pixels; the handler treats that as a failed background removal.
        """
        ...

    async def thumbnail_webp(self, cutout_png: bytes) -> bytes:
        """Return a small WebP preview (the platform expects at most 200 KB)."""
        ...
