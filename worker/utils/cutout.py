"""What every background remover does around its network: read the photo, measure the garment, write the PNG.

Shared by the BiRefNet and U²-Netp adapters so the two cannot drift apart on the parts that are not the model:
which photos are refused, what counts as "no garment", and what the cut-out file looks like (RGBA PNG, no EXIF
or ICC profile). Pure functions, blocking; the adapters call them inside ``run_blocking``.
"""
from __future__ import annotations

import io

import numpy as np
from numpy.typing import NDArray
from PIL import Image, ImageOps, UnidentifiedImageError

from shared.exceptions import BackgroundRemovalError

# A photo is the customer's own upload (up to the platform's 10 MB), so this only stops a decompression bomb.
MAX_PIXELS = 50_000_000
# Alpha at least this opaque counts as garment when its area is measured.
VISIBLE = 128
# Less garment than this is no garment: a blank wall, a photo of the floor.
MIN_FOREGROUND_SHARE = 0.005


def decode_photo(photo: bytes, *, max_pixels: int = MAX_PIXELS) -> Image.Image:
    """Open the photo upright and in RGB, turning anything unreadable into the failure the platform understands."""
    try:
        image = Image.open(io.BytesIO(photo))
        if image.width * image.height > max_pixels:  # header only; nothing is decoded yet
            raise BackgroundRemovalError("The photo is too large to process")
        return (ImageOps.exif_transpose(image) or image).convert("RGB")
    except BackgroundRemovalError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as error:
        raise BackgroundRemovalError("The photo could not be read") from error


def foreground_share(alpha: NDArray[np.uint8]) -> float:
    """The part of the picture that is garment, 0..1."""
    return float(np.count_nonzero(alpha >= VISIBLE)) / float(alpha.size)


def encode_cutout(image: Image.Image, alpha: NDArray[np.uint8], *, min_share: float = MIN_FOREGROUND_SHARE) -> bytes:
    """The photo with ``alpha`` as its transparency, as PNG bytes; refused if too little of it is garment."""
    if foreground_share(alpha) < min_share:
        raise BackgroundRemovalError("No garment could be found in the photo")
    result = image.convert("RGBA")
    result.putalpha(Image.fromarray(alpha, mode="L"))
    buffer = io.BytesIO()
    result.save(buffer, format="PNG")  # no EXIF or ICC profile is carried over
    return buffer.getvalue()
