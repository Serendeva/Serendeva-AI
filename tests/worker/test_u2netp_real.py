"""The real U²-Netp model (opt-in): runs only when its pinned file is in MODEL_WEIGHTS_DIR.

    MODEL_WEIGHTS_DIR=weights python scripts/fetch_model_weights.py --only u2netp
    MODEL_WEIGHTS_DIR=weights python -m pytest tests/worker/test_u2netp_real.py

Skipped in CI and anywhere the file is absent. Checks what the fake-session tests cannot: that the pinned file
loads and runs, and that it separates a synthetic subject from its background. Quality on real garment photos
is NOT checked here (it needs real photos: BL-099's contact sheet).
"""
from __future__ import annotations

import io
import os

import numpy as np
import pytest
from PIL import Image, ImageDraw

from worker.adapters.u2netp.u2netp_background_remover import U2NetpBackgroundRemover
from worker.adapters.u2netp.weights import U2NETP
from worker.utils.cutout import foreground_share

WEIGHTS_DIR = os.environ.get("MODEL_WEIGHTS_DIR", "")
_FOLDER = U2NETP.folder(WEIGHTS_DIR) if WEIGHTS_DIR else None
pytestmark = pytest.mark.skipif(
    _FOLDER is None or not (_FOLDER / "u2netp.onnx").is_file(),
    reason="U2-Netp weights not present (set MODEL_WEIGHTS_DIR and run scripts/fetch_model_weights.py)",
)


@pytest.fixture(scope="module")
def remover() -> U2NetpBackgroundRemover:
    return U2NetpBackgroundRemover.load(WEIGHTS_DIR, threads=2)


def _subject_on_plain_background() -> tuple[bytes, float]:
    """A dark-blue shirt-like shape on a light floor; returns the PNG and the shape's share of the picture."""
    size = 480
    image = Image.new("RGB", (size, size), (235, 228, 215))
    draw = ImageDraw.Draw(image)
    draw.rectangle((140, 150, 340, 400), fill=(30, 50, 120))  # body
    draw.rectangle((90, 150, 390, 215), fill=(30, 50, 120))  # shoulders and sleeves
    shape = Image.new("L", (size, size), 0)
    shape_draw = ImageDraw.Draw(shape)
    shape_draw.rectangle((140, 150, 340, 400), fill=255)
    shape_draw.rectangle((90, 150, 390, 215), fill=255)
    share = float(np.count_nonzero(np.asarray(shape))) / (size * size)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue(), share


async def test_a_synthetic_subject_is_cut_out_with_about_its_own_area(remover: U2NetpBackgroundRemover) -> None:
    photo, share = _subject_on_plain_background()
    result = Image.open(io.BytesIO(await remover.remove_background(photo)))
    assert result.mode == "RGBA"
    found = foreground_share(np.asarray(result)[:, :, 3])
    # Decision 0001 judged it by area on a synthetic square. The window is fixed in advance, not tuned.
    assert 0.5 * share <= found <= 1.5 * share


async def test_the_background_corner_is_transparent_and_the_subject_centre_is_opaque(
    remover: U2NetpBackgroundRemover,
) -> None:
    photo, _ = _subject_on_plain_background()
    alpha = np.asarray(Image.open(io.BytesIO(await remover.remove_background(photo))))[:, :, 3]
    assert alpha[10, 10] < 64
    assert alpha[300, 240] > 192
