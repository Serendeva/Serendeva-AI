"""U²-Netp background remover: the mask arithmetic and the failure mapping, without the real model.

A fake session answers with a chosen saliency map, so what is under test is everything around the network:
the input it is given, how its answer becomes an alpha channel, and which input becomes which failure.
The real model has its own opt-in test (test_u2netp_real.py).
"""
from __future__ import annotations

import io
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from PIL import Image

from shared.exceptions import BackgroundRemovalError, ConfigurationError
from worker.adapters.u2netp import u2netp_background_remover as remover
from worker.adapters.u2netp.u2netp_background_remover import (
    INPUT_SIDE,
    MIN_FOREGROUND_SHARE,
    U2NetpBackgroundRemover,
    cut_out,
    normalise_mask,
    preprocess,
    to_alpha,
)
from worker.adapters.u2netp.weights import U2NETP
from worker.utils.cutout import foreground_share


class FakeSession:
    """Stands in for ``onnxruntime.InferenceSession``: answers every run with the given 320 x 320 saliency map."""

    def __init__(self, saliency: np.ndarray) -> None:
        self._saliency = saliency.astype(np.float32)
        self.fed: list[np.ndarray] = []

    def get_inputs(self) -> list[Any]:
        return [SimpleNamespace(name="input.1")]

    def run(self, names: Any, feeds: dict[str, np.ndarray]) -> list[np.ndarray]:
        self.fed.append(feeds["input.1"])
        fused = self._saliency[np.newaxis, np.newaxis, :, :]
        return [fused, *(np.zeros_like(fused) for _ in range(6))]  # the real model has 7 outputs; the first is fused


def _saliency_square(top: int, left: int, side: int, level: float = 1.0) -> np.ndarray:
    saliency = np.zeros((INPUT_SIDE, INPUT_SIDE), dtype=np.float32)
    saliency[top : top + side, left : left + side] = level
    return saliency


def _png(width: int, height: int, colour: tuple[int, int, int] = (200, 30, 30)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), colour).save(buffer, format="PNG")
    return buffer.getvalue()


# ── the model's input ────────────────────────────────────────────────────────


def test_preprocess_gives_the_shape_and_type_the_network_expects() -> None:
    prepared = preprocess(Image.new("RGB", (500, 300), (10, 120, 240)))
    assert prepared.shape == (1, 3, INPUT_SIDE, INPUT_SIDE)
    assert prepared.dtype == np.float32


def test_preprocess_scales_by_the_images_peak_then_normalises_each_channel() -> None:
    prepared = preprocess(Image.new("RGB", (64, 64), (255, 255, 255)))
    # Every channel is 1.0 after the peak scaling; then (1 - mean) / std with the ImageNet statistics.
    assert prepared[0, 0, 0, 0] == pytest.approx((1 - 0.485) / 0.229, rel=1e-4)
    assert prepared[0, 1, 5, 5] == pytest.approx((1 - 0.456) / 0.224, rel=1e-4)
    assert prepared[0, 2, 9, 9] == pytest.approx((1 - 0.406) / 0.225, rel=1e-4)


def test_preprocess_survives_a_black_image() -> None:
    assert np.isfinite(preprocess(Image.new("RGB", (32, 32), (0, 0, 0)))).all()


# ── the mask arithmetic ──────────────────────────────────────────────────────


def test_normalise_mask_stretches_to_zero_one() -> None:
    assert normalise_mask(np.array([[2.0, 4.0], [6.0, 4.0]])).tolist() == [[0.0, 0.5], [1.0, 0.5]]


def test_normalise_mask_of_a_flat_map_is_all_zeros_not_nan() -> None:
    flat = normalise_mask(np.full((4, 4), 0.7))
    assert not flat.any()
    assert np.isfinite(flat).all()


def test_normalise_mask_of_a_map_with_nan_is_all_zeros() -> None:
    assert not normalise_mask(np.array([[0.0, np.nan], [1.0, 0.5]])).any()


def test_to_alpha_is_background_below_the_low_edge_and_garment_above_the_high_edge() -> None:
    alpha = to_alpha(np.array([0.0, 0.1, 0.5, 0.9, 1.0]))
    assert alpha.dtype == np.uint8
    assert alpha[0] == 0 and alpha[1] == 0
    assert alpha[3] == 255 and alpha[4] == 255
    assert alpha[2] in (127, 128)  # the middle of the ramp


def test_to_alpha_never_goes_down_as_the_saliency_goes_up() -> None:
    alpha = to_alpha(np.linspace(0.0, 1.0, 101))
    assert (np.diff(alpha.astype(int)) >= 0).all()


def test_foreground_share_counts_the_visible_part() -> None:
    alpha = np.zeros((10, 10), dtype=np.uint8)
    alpha[:5] = 255
    assert foreground_share(alpha) == pytest.approx(0.5)


# ── a whole cut-out ──────────────────────────────────────────────────────────


def test_cut_out_makes_the_garment_opaque_and_the_rest_transparent() -> None:
    # A square holding a quarter of the 320 x 320 map, on a photo that is not square.
    session = FakeSession(_saliency_square(top=80, left=80, side=160))
    result = Image.open(io.BytesIO(cut_out(session, _png(400, 200))))
    assert result.mode == "RGBA"
    assert result.size == (400, 200)
    alpha = np.asarray(result)[:, :, 3]
    assert foreground_share(alpha) == pytest.approx(0.25, abs=0.03)
    assert alpha[100, 200] == 255  # the middle of the picture is garment
    assert alpha[2, 2] == 0  # a corner is background


def test_cut_out_keeps_the_garments_own_colours() -> None:
    session = FakeSession(_saliency_square(top=60, left=60, side=200))
    pixels = np.asarray(Image.open(io.BytesIO(cut_out(session, _png(320, 320, (200, 30, 30))))))
    assert tuple(pixels[160, 160, :3]) == (200, 30, 30)


def test_cut_out_gives_the_network_the_prepared_photo() -> None:
    session = FakeSession(_saliency_square(top=80, left=80, side=160))
    cut_out(session, _png(123, 77))
    assert len(session.fed) == 1
    assert session.fed[0].shape == (1, 3, INPUT_SIDE, INPUT_SIDE)


def test_cut_out_turns_a_rotated_photo_upright_first() -> None:
    exif = Image.Exif()
    exif[0x0112] = 6  # "rotate 90 degrees clockwise to display"
    buffer = io.BytesIO()
    Image.new("RGB", (60, 40), (10, 200, 10)).save(buffer, format="JPEG", exif=exif)
    session = FakeSession(_saliency_square(top=80, left=80, side=160))
    result = Image.open(io.BytesIO(cut_out(session, buffer.getvalue())))
    assert result.size == (40, 60)


def test_cut_out_carries_no_metadata() -> None:
    exif = Image.Exif()
    exif[0x010F] = "Some Phone Maker"
    buffer = io.BytesIO()
    Image.new("RGB", (80, 80), (10, 200, 10)).save(buffer, format="JPEG", exif=exif)
    result = Image.open(io.BytesIO(cut_out(FakeSession(_saliency_square(80, 80, 160)), buffer.getvalue())))
    assert not result.getexif()
    assert "icc_profile" not in result.info


# ── failures ─────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("photo", [b"", b"not an image at all", _png(50, 50)[:40]], ids=["empty", "text", "truncated"])
def test_an_unreadable_photo_is_a_background_removal_error_not_a_stack_trace(photo: bytes) -> None:
    session = FakeSession(_saliency_square(80, 80, 160))
    with pytest.raises(BackgroundRemovalError, match="could not be read"):
        cut_out(session, photo)
    assert session.fed == []  # nothing reached the network


def test_a_photo_over_the_pixel_limit_is_refused_before_it_is_decoded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(remover, "MAX_PIXELS", 100)
    with pytest.raises(BackgroundRemovalError, match="too large"):
        cut_out(FakeSession(_saliency_square(80, 80, 160)), _png(50, 50))


def test_a_flat_map_means_no_garment() -> None:
    with pytest.raises(BackgroundRemovalError, match="No garment"):
        cut_out(FakeSession(np.full((INPUT_SIDE, INPUT_SIDE), 0.4)), _png(200, 200))


def test_a_speck_is_not_a_garment() -> None:
    # 4 x 4 of 320 x 320 is 0.016 percent of the picture: far below the minimum share.
    speck = _saliency_square(top=100, left=100, side=4)
    assert 16 / (INPUT_SIDE * INPUT_SIDE) < MIN_FOREGROUND_SHARE
    with pytest.raises(BackgroundRemovalError, match="No garment"):
        cut_out(FakeSession(speck), _png(200, 200))


# ── the adapter ──────────────────────────────────────────────────────────────


async def test_remove_background_answers_a_cutout_png() -> None:
    adapter = U2NetpBackgroundRemover(FakeSession(_saliency_square(80, 80, 160)))
    result = await adapter.remove_background(_png(300, 300))
    assert Image.open(io.BytesIO(result)).mode == "RGBA"


async def test_remove_background_passes_the_failure_on_unchanged() -> None:
    adapter = U2NetpBackgroundRemover(FakeSession(_saliency_square(80, 80, 160)))
    with pytest.raises(BackgroundRemovalError):
        await adapter.remove_background(b"nope")


def test_load_refuses_a_missing_weights_file(tmp_path: Any) -> None:
    with pytest.raises(ConfigurationError, match="missing from MODEL_WEIGHTS_DIR"):
        U2NetpBackgroundRemover.load(tmp_path)


def test_load_refuses_a_file_that_is_not_the_pinned_one(tmp_path: Any) -> None:
    folder = U2NETP.folder(tmp_path)
    folder.mkdir(parents=True)
    (folder / "u2netp.onnx").write_bytes(b"not the model")
    with pytest.raises(ConfigurationError, match="does not match its pinned SHA-256"):
        U2NetpBackgroundRemover.load(tmp_path)
