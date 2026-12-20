"""The procedural mannequin: its measurements-to-shape rules, its geometry, its .glb and its thumbnail (BL-110).

Offline and quick: trimesh and numpy only, no model. The checks are about the mesh being a sound body, not about
how it looks (the thumbnail test only proves a body is drawn and that its size follows the measurements).
"""

from __future__ import annotations

import io

import numpy as np
import pytest
import trimesh
from PIL import Image

from shared.exceptions import BodyFittingError
from worker.adapters.mannequin import body_shape
from worker.adapters.mannequin.body_shape import build_geometry, resolve_shape
from worker.adapters.mannequin.mannequin_mesh_builder import DEFAULT_SKIN_TONE, MannequinMeshBuilder, skin_rgba
from worker.adapters.mannequin.thumbnail_renderer import HEIGHT, WIDTH, MannequinThumbnailRenderer

MEASURED = {"heightCm": 175.5, "chestCm": 96.2, "waistCm": 82.1, "hipsCm": 98.0}


def mesh_of(measurements: dict[str, float]) -> trimesh.Trimesh:
    geometry = build_geometry(resolve_shape(measurements))
    return trimesh.Trimesh(geometry.vertices, geometry.faces, process=False)


# ── from measurements to a shape ─────────────────────────────────────────────


def test_missing_measurements_are_taken_from_the_height() -> None:
    shape = resolve_shape({"heightCm": 180})
    assert (
        shape.height == 180 and shape.waist == pytest.approx(0.46 * 180) and shape.inseam == pytest.approx(0.45 * 180)
    )


def test_no_measurement_at_all_gives_an_average_adult() -> None:
    assert resolve_shape({}).height == body_shape.DEFAULT_HEIGHT_CM


def test_what_the_user_gave_is_kept_when_it_is_plausible() -> None:
    assert resolve_shape(MEASURED).waist == 82.1 and resolve_shape(MEASURED).chest == 96.2


def test_an_absurd_value_is_clamped_not_rejected() -> None:
    shape = resolve_shape({"heightCm": 170, "waistCm": 8, "hipsCm": 900, "heightCm_typo": 5})
    assert shape.waist == pytest.approx(0.30 * 170) and shape.hips == pytest.approx(1.10 * 170)
    assert resolve_shape({"heightCm": 20}).height == body_shape.HEIGHT_RANGE_CM[0]


@pytest.mark.parametrize("bad", [0, -5, float("nan"), float("inf"), True, "170"])
def test_a_value_with_no_meaning_is_a_mesh_failure(bad: object) -> None:
    with pytest.raises(BodyFittingError):
        resolve_shape({"heightCm": 170, "waistCm": bad})  # type: ignore[dict-item]


# ── the geometry ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "measurements", [MEASURED, {}, {"heightCm": 120}, {"heightCm": 210, "waistCm": 130, "chestCm": 120}]
)
def test_the_body_is_one_closed_outward_facing_surface(measurements: dict[str, float]) -> None:
    mesh = mesh_of(measurements)
    assert mesh.is_watertight and mesh.volume > 0.02  # litres of a person: tens
    assert 2_000 < len(mesh.faces) < 12_000  # light enough for a phone


def test_the_body_stands_on_the_floor_at_the_requested_height() -> None:
    low, high = mesh_of(MEASURED).bounds
    assert low[1] == pytest.approx(0.0, abs=1e-9)
    assert high[1] == pytest.approx(1.755, rel=0.02)  # the head's top follows the declared height within 2%
    assert (low[0] + high[0]) / 2 == pytest.approx(0.0, abs=1e-6)  # centred left to right


def test_the_body_is_left_right_symmetric_and_faces_forward() -> None:
    vertices = mesh_of(MEASURED).vertices
    mirrored = vertices * np.array([-1.0, 1.0, 1.0])
    # every vertex has a mirror image: the nearest vertex to each mirrored one is itself, to a millionth of a metre
    gaps = np.linalg.norm(mirrored[:, None, :] - vertices[None, :, :], axis=2).min(axis=1)
    assert gaps.max() < 1e-6
    assert vertices[:, 2].max() > -vertices[:, 2].min()  # feet and chest point to +z


def test_measurements_change_the_shape_in_the_right_direction() -> None:
    slim, wide = (
        mesh_of({**MEASURED, "waistCm": 65, "hipsCm": 85}),
        mesh_of({**MEASURED, "waistCm": 110, "hipsCm": 115}),
    )
    assert wide.volume > slim.volume * 1.15
    tall, short = mesh_of({"heightCm": 195}), mesh_of({"heightCm": 150})
    assert tall.bounds[1][1] > short.bounds[1][1] + 0.4
    long_arms, short_arms = mesh_of({**MEASURED, "armLengthCm": 70}), mesh_of({**MEASURED, "armLengthCm": 50})
    assert long_arms.bounds[0][1] == short_arms.bounds[0][1]  # arms do not move the floor; they reach further down
    assert long_arms.faces.shape == short_arms.faces.shape


def test_the_same_measurements_always_give_the_same_mesh() -> None:
    first, second = build_geometry(resolve_shape(MEASURED)), build_geometry(resolve_shape(MEASURED))
    assert np.array_equal(first.vertices, second.vertices) and np.array_equal(first.faces, second.faces)


# ── the .glb ─────────────────────────────────────────────────────────────────


async def test_the_builder_returns_a_valid_glb_with_the_skin_colour_and_the_polygon_count() -> None:
    mesh = await MannequinMeshBuilder().build(MEASURED, skin_tone="#8D5524")
    assert mesh.glb[:4] == b"glTF"
    loaded = trimesh.load(io.BytesIO(mesh.glb), file_type="glb", force="mesh")
    assert len(loaded.faces) == mesh.poly_count and loaded.is_watertight
    assert list(loaded.visual.material.baseColorFactor) == [0x8D, 0x55, 0x24, 255]
    assert len(mesh.glb) < 500_000  # a few tens of kilobytes: it is downloaded to a phone


async def test_the_glb_bytes_are_the_same_every_time() -> None:
    builder = MannequinMeshBuilder()
    assert (await builder.build(MEASURED, skin_tone=None)).glb == (await builder.build(MEASURED, skin_tone=None)).glb


@pytest.mark.parametrize("tone", [None, "", "8D5524", "#8D55", "#GGGGGG", "red", "#8D5524; drop"])
def test_a_missing_or_bad_skin_tone_falls_back_to_the_default(tone: str | None) -> None:
    assert skin_rgba(tone) == skin_rgba(DEFAULT_SKIN_TONE)


async def test_an_impossible_measurement_is_reported_as_a_mesh_failure() -> None:
    with pytest.raises(BodyFittingError):
        await MannequinMeshBuilder().build({"heightCm": -1}, skin_tone=None)


# ── the thumbnail ────────────────────────────────────────────────────────────


async def test_the_thumbnail_is_a_webp_with_a_body_on_a_plain_background() -> None:
    glb = (await MannequinMeshBuilder().build(MEASURED, skin_tone="#8D5524")).glb
    webp = await MannequinThumbnailRenderer().render(glb)
    picture = Image.open(io.BytesIO(webp))
    assert picture.format == "WEBP" and picture.size == (WIDTH, HEIGHT)
    pixels = np.asarray(picture.convert("RGB")).astype(int)
    background = pixels[2, 2]
    body = np.any(np.abs(pixels - background) > 25, axis=2)
    assert 0.08 < body.mean() < 0.40  # a figure, not blank and not filling the frame
    rows = np.where(body.any(axis=1))[0]
    assert rows.min() < HEIGHT * 0.12 and rows.max() > HEIGHT * 0.88  # head near the top, feet near the bottom


async def test_a_wider_body_is_drawn_wider() -> None:
    renderer, builder = MannequinThumbnailRenderer(), MannequinMeshBuilder()

    async def body_width(measurements: dict[str, float]) -> int:
        picture = Image.open(io.BytesIO(await renderer.render((await builder.build(measurements, skin_tone=None)).glb)))
        pixels = np.asarray(picture.convert("RGB")).astype(int)
        body = np.any(np.abs(pixels - pixels[2, 2]) > 25, axis=2)
        return int(body.sum())

    assert await body_width({"heightCm": 175, "waistCm": 115, "hipsCm": 120, "chestCm": 115}) > await body_width(
        {"heightCm": 175, "waistCm": 65, "hipsCm": 85, "chestCm": 85}
    )


async def test_the_same_mesh_gives_the_same_picture() -> None:
    glb = (await MannequinMeshBuilder().build(MEASURED, skin_tone=None)).glb
    renderer = MannequinThumbnailRenderer()
    assert await renderer.render(glb) == await renderer.render(glb)


@pytest.mark.parametrize("glb", [b"", b"not a glb", b"glTF" + b"\x00" * 20])
async def test_a_file_that_is_not_a_mesh_is_a_mesh_failure(glb: bytes) -> None:
    with pytest.raises(BodyFittingError):
        await MannequinThumbnailRenderer().render(glb)
