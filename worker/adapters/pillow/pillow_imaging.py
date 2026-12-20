"""GarmentImagingPort backed by Pillow (decode, resize, WebP) and scikit-learn (K-Means colours).

Colours are measured from the garment's own pixels, never asked of a model. Everything here is
deterministic (fixed seeds, fixed subsample) because the handler must be re-runnable: the same cut-out
always yields the same colours and the same thumbnail bytes.

The decode/resize/cluster work is CPU-bound, so the public coroutines hand it to ``run_blocking``;
running it on the event loop would stall BullMQ lock renewal and get jobs processed twice.
"""
from __future__ import annotations

import io
from collections import Counter

import numpy as np
from PIL import Image, UnidentifiedImageError
from sklearn.cluster import KMeans

from shared.exceptions import BackgroundRemovalError
from worker.utils.blocking import run_blocking

# The cut-out is our own remover's output, so this only guards against a runaway/hostile input.
MAX_PIXELS = 50_000_000
THUMBNAIL_MAX_BYTES = 200_000  # the platform's limit for thumb.webp (CONTRACTS_AND_EVENTS.md §6)
_THUMBNAIL_SIDES = (512, 384, 256)  # longest side, tried largest first
_THUMBNAIL_QUALITIES = (80, 70, 60, 50, 40, 30)

_ALPHA_VISIBLE = 128  # pixels at least this opaque count as garment; the rest is removed background
_SAMPLE_SIZE = 10_000  # K-Means runs on at most this many pixels
_MAX_COLOURS = 3
_MERGE_DISTANCE = 40.0  # RGB distance under which two cluster centres count as the same colour
_MIN_SHARE = 0.05  # a colour covering less of the garment than this is noise, not a palette entry


def _open(png: bytes) -> Image.Image:
    """Decode a cut-out, turning anything unreadable into the failure the platform understands."""
    try:
        image = Image.open(io.BytesIO(png))
        if image.width * image.height > MAX_PIXELS:  # header only; nothing is decoded yet
            raise BackgroundRemovalError("The cut-out is too large to process")
        image.load()
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise BackgroundRemovalError("The cut-out could not be read") from None
    return image.convert("RGBA")


def dominant_colors(cutout_png: bytes) -> tuple[str, ...]:
    """Up to three ``#RRGGBB`` colours of the visible garment, most dominant first; empty if none."""
    rgba = np.asarray(_open(cutout_png))
    pixels = rgba[rgba[..., 3] >= _ALPHA_VISIBLE][:, :3]
    if len(pixels) == 0:
        return ()
    if len(pixels) > _SAMPLE_SIZE:
        chosen = np.random.default_rng(0).choice(len(pixels), _SAMPLE_SIZE, replace=False)
        pixels = pixels[np.sort(chosen)]

    unique = np.unique(pixels, axis=0)
    clusters = min(_MAX_COLOURS, len(unique))
    if clusters == 1:
        return (_hex(unique[0]),)

    model = KMeans(n_clusters=clusters, n_init=10, random_state=0).fit(pixels.astype(np.float64))
    counts = Counter(model.labels_.tolist())
    ranked = sorted(range(clusters), key=lambda c: (-counts[c], c))  # biggest cluster first, ties by index

    kept: list[int] = []
    for cluster in ranked:
        centre = model.cluster_centers_[cluster]
        is_noise = kept and counts[cluster] / len(pixels) < _MIN_SHARE
        is_duplicate = any(np.linalg.norm(centre - model.cluster_centers_[k]) < _MERGE_DISTANCE for k in kept)
        if not (is_noise or is_duplicate):
            kept.append(cluster)
    return tuple(_hex(model.cluster_centers_[c]) for c in kept)


def _hex(rgb: np.ndarray) -> str:
    red, green, blue = (int(round(float(v))) for v in rgb)
    return f"#{red:02X}{green:02X}{blue:02X}"


def thumbnail_webp(cutout_png: bytes) -> bytes:
    """A WebP preview that keeps transparency and fits the platform's 200 KB limit."""
    image = _open(cutout_png)
    smallest = b""
    for side in _THUMBNAIL_SIDES:
        scaled = image.copy()
        scaled.thumbnail((side, side), Image.Resampling.LANCZOS)  # keeps aspect ratio, never upscales
        for quality in _THUMBNAIL_QUALITIES:
            buffer = io.BytesIO()
            scaled.save(buffer, format="WEBP", quality=quality)  # no EXIF/ICC is carried over
            smallest = buffer.getvalue()
            if len(smallest) <= THUMBNAIL_MAX_BYTES:
                return smallest
    return smallest  # unreachable in practice: 256 px at quality 30 is a few tens of KB


class PillowImaging:
    def __init__(self, *, timeout_s: float = 20.0) -> None:
        self._timeout_s = timeout_s

    async def dominant_colors(self, cutout_png: bytes) -> tuple[str, ...]:
        return await run_blocking(dominant_colors, cutout_png, timeout_s=self._timeout_s)

    async def thumbnail_webp(self, cutout_png: bytes) -> bytes:
        return await run_blocking(thumbnail_webp, cutout_png, timeout_s=self._timeout_s)
