"""BackgroundRemoverPort backed by BiRefNet (512 x 512 checkpoint, ONNX) run directly with onnxruntime.

Decision 0003: the main background remover, because U²-Netp left background behind or lost the garment on
messy home photos (a patterned bedsheet, a carpet, a hanger in a room). Same rules as decision 0001: no
``rembg`` package, no hosted service, no photo leaves the container.

The pipeline is the one the checkpoint was trained with (its ``preprocessor_config.json``): scale the photo to
512 x 512 (bilinear), divide by 255, normalise with the ImageNet statistics, run the network, turn its one
output (logits) into probabilities with a sigmoid, scale that back to the photo's size and use it as the alpha
channel. It is the pipeline measured in decision 0003, so the adapter matches the numbers written there.

Memory: one inference needs about 3.5 GB (most of it the network's own activations, not the 940 MB file), so the
adapter runs **one inference at a time** even when the `garment` queue runs two jobs (concurrency 2). The second
job waits for its turn; the wait does not count against the timeout. The memory arena is turned off so the
process gives those buffers back between photos instead of keeping its largest one.

The mask arithmetic is in small pure functions (``preprocess``, ``to_probability``, ``to_alpha``) so it is tested
without the model; reading the photo and writing the PNG are shared with U²-Netp (``worker/utils/cutout.py``). The
work is CPU-bound, so the public coroutine hands it to ``run_blocking``; running it on the event loop would stall
BullMQ lock renewal and get jobs processed twice.

Failure mapping (``BackgroundRemoverPort``): a photo that cannot be decoded, is too large, or holds no garment
at all raises ``BackgroundRemovalError``. A wrong or missing weights file is a ``ConfigurationError`` when the
adapter is built, before any job is taken.
"""
from __future__ import annotations

import asyncio
import os
import threading
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray
from PIL import Image

from worker.adapters.birefnet.weights import BIREFNET_512
from worker.utils.blocking import run_blocking
from worker.utils.cutout import MAX_PIXELS, MIN_FOREGROUND_SHARE, decode_photo, encode_cutout
from worker.utils.model_weights import verify

INPUT_SIDE = 512  # the checkpoint's training size
_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)  # ImageNet statistics, as the model was trained
_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)
# The slowest of 100 photos took 17 s on an 8-core laptop (decision 0003); a server CPU is slower. Far below the
# platform's stale-job sweep (15 minutes), so the worker fails cleanly first.
DEFAULT_TIMEOUT_S = 120.0


def preprocess(image: Image.Image) -> NDArray[np.float32]:
    """The network's input: shape (1, 3, 512, 512), scaled to 0..1, then normalised per channel."""
    resized = image.convert("RGB").resize((INPUT_SIDE, INPUT_SIDE), Image.Resampling.BILINEAR)
    pixels = np.asarray(resized, dtype=np.float32) / 255.0
    normalised = (pixels - _MEAN) / _STD
    return np.asarray(normalised.transpose(2, 0, 1)[np.newaxis, ...], dtype=np.float32)


def to_probability(logits: NDArray[Any]) -> NDArray[np.float64]:
    """The network's logits as 0..1. Anything not finite (a broken run) counts as background."""
    values = np.asarray(logits, dtype=np.float64)
    values = np.where(np.isfinite(values), values, -np.inf)
    # The two halves keep exp() from overflowing on the large logits this model gives (|x| up to about 70).
    positive = values >= 0
    result = np.empty_like(values)
    result[positive] = 1.0 / (1.0 + np.exp(-values[positive]))
    exp_negative = np.exp(values[~positive])
    result[~positive] = exp_negative / (1.0 + exp_negative)
    return result


def to_alpha(probability: NDArray[np.float64]) -> NDArray[np.uint8]:
    """The alpha channel: the probability itself, 0..255 (the soft edge is the model's own)."""
    return np.asarray(np.rint(np.clip(probability, 0.0, 1.0) * 255.0), dtype=np.uint8)


def cut_out(session: Any, photo: bytes) -> bytes:
    """Photo bytes in, a PNG with the garment opaque and the rest transparent out. Blocking."""
    image = decode_photo(photo, max_pixels=MAX_PIXELS)  # this module's name, so a test can lower the limit
    input_name = session.get_inputs()[0].name
    (logits, *_) = session.run(None, {input_name: preprocess(image)})  # one output: (1, 1, 512, 512)
    small = Image.fromarray(to_alpha(to_probability(np.asarray(logits)[0, 0])), mode="L")
    alpha = np.asarray(small.resize(image.size, Image.Resampling.BILINEAR), dtype=np.uint8)
    return encode_cutout(image, alpha, min_share=MIN_FOREGROUND_SHARE)


class BiRefNetBackgroundRemover:
    """The loaded model. Build once (``load``) and share; it runs one inference at a time (see the module note)."""

    def __init__(self, session: Any, *, timeout_s: float = DEFAULT_TIMEOUT_S) -> None:
        self._session = session
        self._timeout_s = timeout_s
        self._turn = asyncio.Lock()  # jobs queue here, so waiting is not counted against the timeout
        # Also held inside the thread: a timed-out call keeps running (a thread cannot be killed), and the next
        # photo must not start beside it and double the memory.
        self._running = threading.Lock()

    @classmethod
    def load(
        cls, weights_dir: str | Path, *, threads: int = 0, timeout_s: float = DEFAULT_TIMEOUT_S
    ) -> BiRefNetBackgroundRemover:
        """Check the pinned file (ConfigurationError if wrong or missing), then load it.

        ``threads=0`` lets onnxruntime pick; a smaller number caps the CPU one inference may use.
        """
        # No usage telemetry leaves the worker. The variable must be set before onnxruntime is first
        # imported (Dockerfile.worker sets it too); the call covers an import that happened earlier.
        os.environ.setdefault("ORT_DISABLE_TELEMETRY", "1")
        import onnxruntime  # imported lazily: unit tests and the other job types never need it

        onnxruntime.disable_telemetry_events()
        folder = verify(BIREFNET_512, weights_dir)
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = threads
        # Without these the session keeps its largest buffers (about 2 GB) between photos.
        options.enable_cpu_mem_arena = False
        options.enable_mem_pattern = False
        session = onnxruntime.InferenceSession(
            str(folder / "model.onnx"), sess_options=options, providers=["CPUExecutionProvider"]
        )
        return cls(session, timeout_s=timeout_s)

    def _cut_out_alone(self, photo: bytes) -> bytes:
        with self._running:
            return cut_out(self._session, photo)

    async def remove_background(self, image: bytes) -> bytes:
        async with self._turn:
            return await run_blocking(self._cut_out_alone, image, timeout_s=self._timeout_s)
