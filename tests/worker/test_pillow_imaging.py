"""PillowImaging on synthetic cut-outs whose true colours are known. Offline, no fixtures on disk."""
from __future__ import annotations

import io

import numpy as np
import pytest
from PIL import Image

from shared.exceptions import BackgroundRemovalError
from worker.adapters.pillow.pillow_imaging import (
    MAX_PIXELS,
    THUMBNAIL_MAX_BYTES,
    PillowImaging,
    dominant_colors,
    thumbnail_webp,
)

RED, BLUE, GREEN = (255, 0, 0, 255), (0, 0, 255, 255), (0, 255, 0, 255)
CLEAR = (0, 0, 0, 0)


def png(array: np.ndarray, mode: str = "RGBA") -> bytes:
    buffer = io.BytesIO()
    Image.fromarray(array.astype(np.uint8), mode).save(buffer, format="PNG")
    return buffer.getvalue()


def solid(colour: tuple, size: tuple[int, int] = (64, 64)) -> np.ndarray:
    width, height = size
    return np.tile(np.array(colour, dtype=np.uint8), (height, width, 1))


def split(left: tuple, right: tuple, left_share: float, size: int = 100) -> np.ndarray:
    array = solid(right, (size, size))
    array[:, : int(size * left_share)] = left
    return array


# ── colours ──────────────────────────────────────────────────────────────────

def test_a_solid_garment_has_exactly_that_colour() -> None:
    assert dominant_colors(png(solid(RED))) == ("#FF0000",)


def test_two_colours_are_ordered_by_how_much_of_the_garment_they_cover() -> None:
    assert dominant_colors(png(split(RED, BLUE, 0.7))) == ("#FF0000", "#0000FF")
    assert dominant_colors(png(split(RED, BLUE, 0.3))) == ("#0000FF", "#FF0000")


def test_removed_background_does_not_count_as_a_colour() -> None:
    array = solid(CLEAR, (100, 100))
    array[30:70, 30:70] = BLUE  # a blue garment on a transparent canvas
    assert dominant_colors(png(array)) == ("#0000FF",)


def test_a_fully_transparent_cutout_has_no_colours() -> None:
    assert dominant_colors(png(solid(CLEAR))) == ()


def test_near_identical_shades_merge_into_one_colour() -> None:
    array = split((200, 0, 0, 255), (212, 6, 0, 255), 0.5)
    assert len(dominant_colors(png(array))) == 1


def test_a_speck_of_another_colour_is_noise_not_a_palette_entry() -> None:
    array = solid(RED, (100, 100))
    array[:2, :10] = GREEN  # 0.2 % of the garment
    assert dominant_colors(png(array)) == ("#FF0000",)


def test_the_same_cutout_always_gives_the_same_colours() -> None:
    noisy = np.random.default_rng(1).integers(0, 256, (300, 300, 4)).astype(np.uint8)
    noisy[..., 3] = 255
    data = png(noisy)
    assert dominant_colors(data) == dominant_colors(data)  # re-runs must be idempotent


def test_a_large_image_is_sampled_and_still_correct() -> None:
    assert dominant_colors(png(split(RED, BLUE, 0.6, size=2000))) == ("#FF0000", "#0000FF")


# ── thumbnail ────────────────────────────────────────────────────────────────

def test_thumbnail_is_a_small_webp_with_the_same_aspect_ratio() -> None:
    result = Image.open(io.BytesIO(thumbnail_webp(png(solid(RED, (1600, 800))))))
    assert result.format == "WEBP" and result.size == (512, 256)


def test_thumbnail_never_enlarges_a_small_cutout() -> None:
    assert Image.open(io.BytesIO(thumbnail_webp(png(solid(RED, (100, 60)))))).size == (100, 60)


def test_thumbnail_keeps_transparency() -> None:
    array = solid(CLEAR, (200, 200))
    array[50:150, 50:150] = RED
    result = Image.open(io.BytesIO(thumbnail_webp(png(array)))).convert("RGBA")
    assert result.getpixel((0, 0))[3] == 0 and result.getpixel((100, 100))[3] == 255


def noise_png() -> bytes:
    noise = np.random.default_rng(2).integers(0, 256, (1500, 1500, 4)).astype(np.uint8)
    noise[..., 3] = 255
    return png(noise)


def test_thumbnail_of_a_worst_case_photo_fits_the_platform_limit() -> None:
    data = thumbnail_webp(noise_png())
    assert len(data) <= THUMBNAIL_MAX_BYTES
    assert Image.open(io.BytesIO(data)).format == "WEBP"


def test_thumbnail_steps_quality_and_size_down_until_it_fits(monkeypatch: pytest.MonkeyPatch) -> None:
    """Noise at 512 px is ~95 KB, so a 40 KB cap can only be met by shrinking (measured: 384 px)."""
    monkeypatch.setattr("worker.adapters.pillow.pillow_imaging.THUMBNAIL_MAX_BYTES", 40_000)
    data = thumbnail_webp(noise_png())
    assert len(data) <= 40_000
    assert max(Image.open(io.BytesIO(data)).size) < 512


# ── bad input ────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("function", [dominant_colors, thumbnail_webp])
@pytest.mark.parametrize("data", [b"", b"not an image", b"\x89PNG\r\n\x1a\n" + b"truncated"])
def test_an_unreadable_cutout_is_a_background_removal_failure(function, data: bytes) -> None:  # noqa: ANN001
    with pytest.raises(BackgroundRemovalError):
        function(data)


@pytest.mark.parametrize("function", [dominant_colors, thumbnail_webp])
def test_an_oversized_cutout_is_refused_before_decoding(function) -> None:  # noqa: ANN001
    side = int(MAX_PIXELS**0.5) + 100
    with pytest.raises(BackgroundRemovalError):
        function(png(np.zeros((side, side), dtype=np.uint8), mode="L"))


# ── async adapter (what the handler actually calls) ──────────────────────────

async def test_the_async_adapter_runs_the_same_work_off_the_event_loop() -> None:
    imaging = PillowImaging(timeout_s=10)
    data = png(split(RED, BLUE, 0.7))
    assert await imaging.dominant_colors(data) == ("#FF0000", "#0000FF")
    assert Image.open(io.BytesIO(await imaging.thumbnail_webp(data))).format == "WEBP"
