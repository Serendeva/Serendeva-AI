"""BiRefNet background remover: the mask arithmetic, the failure mapping and one-at-a-time, without the real model.

A fake session answers with chosen logits, so what is under test is everything around the network: the input
it is given, how its answer becomes an alpha channel, which input becomes which failure, and that two jobs never
run the network at the same time. The real model has its own opt-in test (test_birefnet_real.py).
"""
from __future__ import annotations

import asyncio
import io
import threading
import time
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from PIL import Image

from shared.exceptions import BackgroundRemovalError, ConfigurationError
from worker.adapters.birefnet import birefnet_background_remover as remover
from worker.adapters.birefnet.birefnet_background_remover import (
    INPUT_SIDE,
    MIN_FOREGROUND_SHARE,
    BiRefNetBackgroundRemover,
    cut_out,
    preprocess,
    to_alpha,
    to_probability,
)
from worker.adapters.birefnet.weights import BIREFNET_512
from worker.utils.cutout import foreground_share

_GARMENT, _BACKGROUND = 30.0, -30.0  # logits of the size the real model gives (about -34 to +70)


class FakeSession:
    """Stands in for ``onnxruntime.InferenceSession``: answers every run with the given 512 x 512 logits."""

    def __init__(self, logits: np.ndarray, *, pause_s: float = 0.0) -> None:
        self._logits = logits.astype(np.float32)
        self._pause_s = pause_s
        self.fed: list[np.ndarray] = []
        self.running = 0
        self.most_at_once = 0
        self._count = threading.Lock()

    def get_inputs(self) -> list[Any]:
        return [SimpleNamespace(name="input_image")]

    def run(self, names: Any, feeds: dict[str, np.ndarray]) -> list[np.ndarray]:
        with self._count:
            self.running += 1
            self.most_at_once = max(self.most_at_once, self.running)
        try:
            if self._pause_s:
                time.sleep(self._pause_s)  # holds the "network" busy so an overlap would be seen
            self.fed.append(feeds["input_image"])
            return [self._logits[np.newaxis, np.newaxis, :, :]]
        finally:
            with self._count:
                self.running -= 1


def _logits_square(top: int, left: int, side: int) -> np.ndarray:
    logits = np.full((INPUT_SIDE, INPUT_SIDE), _BACKGROUND, dtype=np.float32)
    logits[top : top + side, left : left + side] = _GARMENT
    return logits


def _png(width: int, height: int, colour: tuple[int, int, int] = (200, 30, 30)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), colour).save(buffer, format="PNG")
    return buffer.getvalue()


# ── the model's input ────────────────────────────────────────────────────────


def test_preprocess_gives_the_shape_and_type_the_network_expects() -> None:
    prepared = preprocess(Image.new("RGB", (500, 300), (10, 120, 240)))
    assert prepared.shape == (1, 3, INPUT_SIDE, INPUT_SIDE)
    assert prepared.dtype == np.float32


def test_preprocess_divides_by_255_then_normalises_each_channel() -> None:
    # Unlike U²-Netp (scaled by the image's own peak), a mid-grey stays mid-grey: 128 / 255, then ImageNet.
    prepared = preprocess(Image.new("RGB", (64, 64), (128, 128, 128)))
    grey = 128 / 255
    assert prepared[0, 0, 0, 0] == pytest.approx((grey - 0.485) / 0.229, rel=1e-4)
    assert prepared[0, 1, 5, 5] == pytest.approx((grey - 0.456) / 0.224, rel=1e-4)
    assert prepared[0, 2, 9, 9] == pytest.approx((grey - 0.406) / 0.225, rel=1e-4)


# ── the mask arithmetic ──────────────────────────────────────────────────────


def test_to_probability_is_the_sigmoid() -> None:
    assert to_probability(np.array([0.0, 2.0, -2.0])).tolist() == pytest.approx([0.5, 0.880797, 0.119203], rel=1e-5)


def test_to_probability_does_not_overflow_on_the_models_large_logits() -> None:
    with np.errstate(over="raise"):  # a plain 1 / (1 + exp(-x)) overflows at x = -1000
        probability = to_probability(np.array([-1000.0, -70.0, 70.0, 1000.0]))
    assert probability.tolist() == pytest.approx([0.0, 0.0, 1.0, 1.0], abs=1e-12)


def test_to_probability_counts_a_broken_value_as_background() -> None:
    assert to_probability(np.array([np.nan, np.inf, -np.inf])).tolist() == [0.0, 0.0, 0.0]


def test_to_alpha_maps_zero_one_onto_the_full_alpha_range() -> None:
    alpha = to_alpha(np.array([0.0, 0.5, 1.0]))
    assert alpha.dtype == np.uint8
    assert alpha.tolist() == [0, 128, 255]


def test_foreground_share_counts_the_visible_part() -> None:
    alpha = np.zeros((10, 10), dtype=np.uint8)
    alpha[:5] = 255
    assert foreground_share(alpha) == pytest.approx(0.5)


# ── a whole cut-out ──────────────────────────────────────────────────────────


def test_cut_out_makes_the_garment_opaque_and_the_rest_transparent() -> None:
    # A square holding a quarter of the 512 x 512 map, on a photo that is not square.
    session = FakeSession(_logits_square(top=128, left=128, side=256))
    result = Image.open(io.BytesIO(cut_out(session, _png(400, 200))))
    assert result.mode == "RGBA"
    assert result.size == (400, 200)
    alpha = np.asarray(result)[:, :, 3]
    assert foreground_share(alpha) == pytest.approx(0.25, abs=0.03)
    assert alpha[100, 200] == 255  # the middle of the picture is garment
    assert alpha[2, 2] == 0  # a corner is background


def test_cut_out_keeps_the_garments_own_colours() -> None:
    session = FakeSession(_logits_square(top=100, left=100, side=312))
    pixels = np.asarray(Image.open(io.BytesIO(cut_out(session, _png(512, 512, (200, 30, 30))))))
    assert tuple(pixels[256, 256, :3]) == (200, 30, 30)


def test_cut_out_gives_the_network_the_prepared_photo() -> None:
    session = FakeSession(_logits_square(top=128, left=128, side=256))
    cut_out(session, _png(123, 77))
    assert len(session.fed) == 1
    assert session.fed[0].shape == (1, 3, INPUT_SIDE, INPUT_SIDE)


def test_cut_out_turns_a_rotated_photo_upright_first() -> None:
    exif = Image.Exif()
    exif[0x0112] = 6  # "rotate 90 degrees clockwise to display"
    buffer = io.BytesIO()
    Image.new("RGB", (60, 40), (10, 200, 10)).save(buffer, format="JPEG", exif=exif)
    session = FakeSession(_logits_square(top=128, left=128, side=256))
    result = Image.open(io.BytesIO(cut_out(session, buffer.getvalue())))
    assert result.size == (40, 60)


def test_cut_out_carries_no_metadata() -> None:
    exif = Image.Exif()
    exif[0x010F] = "Some Phone Maker"
    buffer = io.BytesIO()
    Image.new("RGB", (80, 80), (10, 200, 10)).save(buffer, format="JPEG", exif=exif)
    result = Image.open(io.BytesIO(cut_out(FakeSession(_logits_square(128, 128, 256)), buffer.getvalue())))
    assert not result.getexif()
    assert "icc_profile" not in result.info


# ── failures ─────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("photo", [b"", b"not an image at all", _png(50, 50)[:40]], ids=["empty", "text", "truncated"])
def test_an_unreadable_photo_is_a_background_removal_error_not_a_stack_trace(photo: bytes) -> None:
    session = FakeSession(_logits_square(128, 128, 256))
    with pytest.raises(BackgroundRemovalError, match="could not be read"):
        cut_out(session, photo)
    assert session.fed == []  # nothing reached the network


def test_a_photo_over_the_pixel_limit_is_refused_before_it_is_decoded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(remover, "MAX_PIXELS", 100)
    session = FakeSession(_logits_square(128, 128, 256))
    with pytest.raises(BackgroundRemovalError, match="too large"):
        cut_out(session, _png(50, 50))
    assert session.fed == []


def test_all_background_means_no_garment() -> None:
    with pytest.raises(BackgroundRemovalError, match="No garment"):
        cut_out(FakeSession(np.full((INPUT_SIDE, INPUT_SIDE), _BACKGROUND)), _png(200, 200))


def test_a_speck_is_not_a_garment() -> None:
    # 6 x 6 of 512 x 512 is 0.014 percent of the picture: far below the minimum share.
    assert 36 / (INPUT_SIDE * INPUT_SIDE) < MIN_FOREGROUND_SHARE
    with pytest.raises(BackgroundRemovalError, match="No garment"):
        cut_out(FakeSession(_logits_square(top=200, left=200, side=6)), _png(200, 200))


# ── the adapter ──────────────────────────────────────────────────────────────


async def test_remove_background_answers_a_cutout_png() -> None:
    adapter = BiRefNetBackgroundRemover(FakeSession(_logits_square(128, 128, 256)))
    result = await adapter.remove_background(_png(300, 300))
    assert Image.open(io.BytesIO(result)).mode == "RGBA"


async def test_remove_background_passes_the_failure_on_unchanged() -> None:
    adapter = BiRefNetBackgroundRemover(FakeSession(_logits_square(128, 128, 256)))
    with pytest.raises(BackgroundRemovalError):
        await adapter.remove_background(b"nope")


async def test_two_jobs_at_once_run_the_network_one_after_the_other() -> None:
    # The garment queue runs two jobs at a time; two BiRefNet inferences together would need about 6 GB.
    session = FakeSession(_logits_square(128, 128, 256), pause_s=0.05)
    adapter = BiRefNetBackgroundRemover(session)
    results = await asyncio.gather(*(adapter.remove_background(_png(64, 64)) for _ in range(3)))
    assert len(results) == 3 and len(session.fed) == 3
    assert session.most_at_once == 1


async def test_a_photo_that_takes_too_long_is_a_timeout() -> None:
    adapter = BiRefNetBackgroundRemover(FakeSession(_logits_square(128, 128, 256), pause_s=0.5), timeout_s=0.05)
    with pytest.raises(TimeoutError):
        await adapter.remove_background(_png(64, 64))


def test_load_refuses_a_missing_weights_file(tmp_path: Any) -> None:
    with pytest.raises(ConfigurationError, match="birefnet-512@b0b30af: model.onnx is missing"):
        BiRefNetBackgroundRemover.load(tmp_path)


def test_load_refuses_a_file_that_is_not_the_pinned_one(tmp_path: Any) -> None:
    folder = BIREFNET_512.folder(tmp_path)
    folder.mkdir(parents=True)
    (folder / "model.onnx").write_bytes(b"not the model")
    with pytest.raises(ConfigurationError, match="does not match its pinned SHA-256"):
        BiRefNetBackgroundRemover.load(tmp_path)
