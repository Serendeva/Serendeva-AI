"""BackgroundRemoverPort backed by U²-Netp (a 4.6 MB salient-object model) run directly with onnxruntime.

Decision 0001: no ``rembg`` package, no hosted service, no photo leaves the container. The pipeline is the
published one for this model: scale the photo to 320 x 320, normalise it, run the network, read its fused
saliency map, scale that back to the photo's size and use it as the alpha channel.

The mask arithmetic is in small pure functions (``normalise_mask``, ``to_alpha``, ``foreground_share``) so it
is tested without the model. The decode, inference and encode work is CPU-bound, so the public coroutine
hands it to ``run_blocking``; running it on the event loop would stall BullMQ lock renewal and get jobs
processed twice.

Failure mapping (``BackgroundRemoverPort``): a photo that cannot be decoded, is too large, or holds no
garment at all raises ``BackgroundRemovalError``. A wrong or missing weights file is a ``ConfigurationError``
when the adapter is built, before any job is taken.
"""
from __future__ import annotations

import io
import os
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray
from PIL import Image, ImageOps, UnidentifiedImageError

from shared.exceptions import BackgroundRemovalError
from worker.adapters.u2netp.weights import U2NETP
from worker.utils.blocking import run_blocking
from worker.utils.model_weights import verify

# A photo is the customer's own upload (up to the platform's 10 MB), so this only stops a decompression bomb.
MAX_PIXELS = 50_000_000
INPUT_SIDE = 320  # the network's input size
_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)  # ImageNet statistics, as the model was trained
_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)

# Saliency below LOW is background, above HIGH is garment, and the band between is the soft edge.
_LOW = 0.1
_HIGH = 0.9
_VISIBLE = 128  # alpha at least this opaque counts as garment when its area is measured
# Less garment than this is no garment: a blank wall, a photo of the floor.
MIN_FOREGROUND_SHARE = 0.005


def preprocess(image: Image.Image) -> NDArray[np.float32]:
    """The network's input: shape (1, 3, 320, 320), each channel scaled by the image's maximum, then normalised."""
    resized = image.convert("RGB").resize((INPUT_SIDE, INPUT_SIDE), Image.Resampling.LANCZOS)
    pixels = np.asarray(resized, dtype=np.float32)
    peak = float(pixels.max())
    if peak > 0.0:
        pixels = pixels / peak
    normalised = (pixels - _MEAN) / _STD
    return np.asarray(normalised.transpose(2, 0, 1)[np.newaxis, ...], dtype=np.float32)


def normalise_mask(raw: NDArray[Any]) -> NDArray[np.float64]:
    """Stretch the network's raw map to 0..1. A flat map (nothing stands out) comes back as all zeros."""
    values = np.asarray(raw, dtype=np.float64)
    low, high = float(values.min()), float(values.max())
    if not np.isfinite(low) or not np.isfinite(high) or high - low < 1e-6:
        return np.zeros_like(values)
    return np.asarray((values - low) / (high - low), dtype=np.float64)


def to_alpha(mask: NDArray[np.float64]) -> NDArray[np.uint8]:
    """The alpha channel: 0 below ``_LOW``, 255 above ``_HIGH`` and a straight ramp between (the soft edge)."""
    ramp = np.clip((mask - _LOW) / (_HIGH - _LOW), 0.0, 1.0)
    return np.asarray(np.rint(ramp * 255.0), dtype=np.uint8)


def foreground_share(alpha: NDArray[np.uint8]) -> float:
    """The part of the picture that is garment, 0..1."""
    return float(np.count_nonzero(alpha >= _VISIBLE)) / float(alpha.size)


def _decode(photo: bytes) -> Image.Image:
    """Open the photo upright and in RGB, turning anything unreadable into the failure the platform understands."""
    try:
        image = Image.open(io.BytesIO(photo))
        if image.width * image.height > MAX_PIXELS:  # header only; nothing is decoded yet
            raise BackgroundRemovalError("The photo is too large to process")
        return (ImageOps.exif_transpose(image) or image).convert("RGB")
    except BackgroundRemovalError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as error:
        raise BackgroundRemovalError("The photo could not be read") from error


def cut_out(session: Any, photo: bytes) -> bytes:
    """Photo bytes in, a PNG with the garment opaque and the rest transparent out. Blocking."""
    image = _decode(photo)
    input_name = session.get_inputs()[0].name
    (fused, *_) = session.run(None, {input_name: preprocess(image)})  # the first output is the fused map
    mask = normalise_mask(np.asarray(fused)[0, 0])
    small = Image.fromarray(np.rint(mask * 255.0).astype(np.uint8), mode="L")
    full = np.asarray(small.resize(image.size, Image.Resampling.LANCZOS), dtype=np.float64) / 255.0
    alpha = to_alpha(full)
    if foreground_share(alpha) < MIN_FOREGROUND_SHARE:
        raise BackgroundRemovalError("No garment could be found in the photo")
    result = image.convert("RGBA")
    result.putalpha(Image.fromarray(alpha, mode="L"))
    buffer = io.BytesIO()
    result.save(buffer, format="PNG")  # no EXIF or ICC profile is carried over
    return buffer.getvalue()


class U2NetpBackgroundRemover:
    """The loaded model. Build once (``load``) and share: the session is safe to call from several threads."""

    def __init__(self, session: Any, *, timeout_s: float = 30.0) -> None:
        self._session = session
        self._timeout_s = timeout_s

    @classmethod
    def load(
        cls, weights_dir: str | Path, *, threads: int = 0, timeout_s: float = 30.0
    ) -> U2NetpBackgroundRemover:
        """Check the pinned file (ConfigurationError if wrong or missing), then load it.

        ``threads=0`` lets onnxruntime pick; a smaller number caps the CPU one inference may use.
        """
        # No usage telemetry leaves the worker. The variable must be set before onnxruntime is first
        # imported (Dockerfile.worker sets it too); the call covers an import that happened earlier.
        os.environ.setdefault("ORT_DISABLE_TELEMETRY", "1")
        import onnxruntime  # imported lazily: unit tests and the other job types never need it

        onnxruntime.disable_telemetry_events()
        folder = verify(U2NETP, weights_dir)
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = threads
        session = onnxruntime.InferenceSession(
            str(folder / "u2netp.onnx"), sess_options=options, providers=["CPUExecutionProvider"]
        )
        return cls(session, timeout_s=timeout_s)

    async def remove_background(self, image: bytes) -> bytes:
        return await run_blocking(cut_out, self._session, image, timeout_s=self._timeout_s)
