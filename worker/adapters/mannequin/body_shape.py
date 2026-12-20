"""The procedural mannequin: body measurements in, triangles out (BL-110, decision 0001).

A plain figure built from lofted ellipses and tubes (torso, neck, head, two legs, two arms, hands and feet), scaled
to the measurements the platform has. Nothing but numpy: no body model, no licence, no download, and the same
measurements always give the same mesh. It is a mannequin, not the person's likeness; SMPL-X can replace it later
behind ``BodyMeshBuilderPort`` without touching the handler.

Units: the figure is built in centimetres and handed out in metres, y up, facing +z, feet on y = 0, centred on x = 0.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np

from shared.exceptions import BodyFittingError

# The contract's measurement names (AvatarGenerateData.measurements). The platform sends only the ones it has.
HEIGHT = "heightCm"
CHEST = "chestCm"
WAIST = "waistCm"
HIPS = "hipsCm"
SHOULDER_WIDTH = "shoulderWidthCm"
ARM_LENGTH = "armLengthCm"
INSEAM = "inseamCm"
NECK = "neckCircCm"

DEFAULT_HEIGHT_CM = 170.0
HEIGHT_RANGE_CM = (100.0, 230.0)

# A missing measurement is taken as this fraction of the height (an average adult), and a given one is kept
# inside (low, high) times the height. The range is wide on purpose: it stops a typo (a waist of 8 cm) from
# producing a broken mesh, not a real body from being drawn. Clamped, never rejected: the user still gets an avatar.
_PROPORTIONS: dict[str, tuple[float, float, float]] = {
    # name: (average fraction of height, lowest, highest)
    CHEST: (0.55, 0.40, 1.10),
    WAIST: (0.46, 0.30, 1.00),
    HIPS: (0.56, 0.42, 1.10),
    SHOULDER_WIDTH: (0.23, 0.17, 0.30),
    ARM_LENGTH: (0.33, 0.25, 0.42),
    INSEAM: (0.45, 0.38, 0.50),
    NECK: (0.21, 0.15, 0.28),
}

_SEGMENTS = 24  # points around each ring
# How deep the body is compared with how wide (half-depth / half-width) at the chest, waist and hips.
_CHEST_DEPTH, _WAIST_DEPTH, _HIPS_DEPTH = 0.68, 0.72, 0.66


@dataclass(frozen=True)
class BodyShape:
    """Every dimension the figure needs, in centimetres, after defaults and limits."""

    height: float
    chest: float
    waist: float
    hips: float
    shoulder_width: float
    arm_length: float
    inseam: float
    neck: float


@dataclass(frozen=True)
class Geometry:
    """Triangles of one closed, outward-facing surface (several closed parts side by side)."""

    vertices: np.ndarray  # (N, 3) float64, metres
    faces: np.ndarray  # (M, 3) int64


def resolve_shape(measurements: Mapping[str, float]) -> BodyShape:
    """Fill in what is missing from the height, keep what is given inside plausible limits.

    Raises BodyFittingError for a value that is not a positive finite number: there is nothing sensible to draw.
    """
    for name, value in measurements.items():
        if name in _PROPORTIONS or name == HEIGHT:
            if not isinstance(value, int | float) or isinstance(value, bool) or not math.isfinite(value) or value <= 0:
                raise BodyFittingError("A body measurement is not a positive number")
    height = min(max(float(measurements.get(HEIGHT, DEFAULT_HEIGHT_CM)), HEIGHT_RANGE_CM[0]), HEIGHT_RANGE_CM[1])

    def pick(name: str) -> float:
        average, low, high = _PROPORTIONS[name]
        given = measurements.get(name)
        chosen = average * height if given is None else float(given)
        return min(max(chosen, low * height), high * height)

    return BodyShape(
        height=height,
        chest=pick(CHEST),
        waist=pick(WAIST),
        hips=pick(HIPS),
        shoulder_width=pick(SHOULDER_WIDTH),
        arm_length=pick(ARM_LENGTH),
        inseam=pick(INSEAM),
        neck=pick(NECK),
    )


def _half_width(circumference: float, depth_ratio: float) -> float:
    """Half-width of the ellipse with this circumference and this depth / width ratio (Ramanujan's perimeter)."""
    a, b = 1.0, depth_ratio
    perimeter_of_unit = math.pi * (3 * (a + b) - math.sqrt((3 * a + b) * (a + 3 * b)))
    return circumference / perimeter_of_unit


def _loft(
    centres: np.ndarray,
    half_widths: np.ndarray,
    half_depths: np.ndarray,
    *,
    segments: int = _SEGMENTS,
) -> tuple[np.ndarray, np.ndarray]:
    """A closed tube through ``centres`` with an elliptical cross-section at each one (capped at both ends).

    The ellipse lies in the plane at right angles to the path; its depth axis follows +z (or +y when the path runs
    along z, as a foot does). Returns outward-facing triangles.
    """
    centres = np.asarray(centres, dtype=np.float64)
    rings = len(centres)
    tangents = np.gradient(centres, axis=0)
    tangents /= np.linalg.norm(tangents, axis=1, keepdims=True)
    reference = np.array([0.0, 0.0, 1.0])
    along_z = np.abs(tangents @ reference) > 0.9
    depth = np.where(along_z[:, None], np.array([0.0, 1.0, 0.0]), reference)
    depth = depth - np.sum(depth * tangents, axis=1, keepdims=True) * tangents
    depth /= np.linalg.norm(depth, axis=1, keepdims=True)
    width = np.cross(tangents, depth)
    theta = np.linspace(0.0, 2.0 * math.pi, segments, endpoint=False)
    around = (
        np.cos(theta)[None, :, None] * np.asarray(half_widths)[:, None, None] * width[:, None, :]
        + np.sin(theta)[None, :, None] * np.asarray(half_depths)[:, None, None] * depth[:, None, :]
    )
    ring_points = (centres[:, None, :] + around).reshape(-1, 3)
    start_centre, end_centre = rings * segments, rings * segments + 1
    vertices = np.vstack([ring_points, centres[0], centres[-1]])

    j = np.arange(segments)
    nxt = (j + 1) % segments
    faces = []
    for i in range(rings - 1):
        a, b = i * segments + j, i * segments + nxt
        c, d = (i + 1) * segments + j, (i + 1) * segments + nxt
        faces.append(np.stack([a, d, b], axis=1))
        faces.append(np.stack([a, c, d], axis=1))
    first, last = j, (rings - 1) * segments + j
    faces.append(np.stack([np.full(segments, start_centre), first, first[nxt]], axis=1))
    faces.append(np.stack([np.full(segments, end_centre), last[nxt], last], axis=1))
    triangles = np.concatenate(faces).astype(np.int64)
    if _signed_volume(vertices, triangles) < 0:  # belt and braces: every part must face outwards
        triangles = triangles[:, ::-1].copy()
    return vertices, triangles


def _signed_volume(vertices: np.ndarray, faces: np.ndarray) -> float:
    a, b, c = vertices[faces[:, 0]], vertices[faces[:, 1]], vertices[faces[:, 2]]
    return float(np.sum(np.einsum("ij,ij->i", a, np.cross(b, c))) / 6.0)


def _along_y(y: np.ndarray, x: float | np.ndarray = 0.0, z: float | np.ndarray = 0.0) -> np.ndarray:
    y = np.asarray(y, dtype=np.float64)
    return np.asarray(np.stack([np.broadcast_to(x, y.shape), y, np.broadcast_to(z, y.shape)], axis=1), dtype=np.float64)


def _smooth(values: np.ndarray) -> np.ndarray:
    """Three-point average with the ends kept, so a profile built from a few key levels has no sharp corners."""
    padded = np.concatenate([[values[0]], values, [values[-1]]])
    return np.asarray((padded[:-2] + 2 * padded[1:-1] + padded[2:]) / 4.0, dtype=np.float64)


def _torso(shape: BodyShape) -> tuple[np.ndarray, np.ndarray]:
    h = shape.height
    hips_a, chest_a, waist_a = (
        _half_width(shape.hips, _HIPS_DEPTH),
        _half_width(shape.chest, _CHEST_DEPTH),
        _half_width(shape.waist, _WAIST_DEPTH),
    )
    hips_b, chest_b, waist_b = hips_a * _HIPS_DEPTH, chest_a * _CHEST_DEPTH, waist_a * _WAIST_DEPTH
    neck_r = shape.neck / (2 * math.pi)
    crotch = shape.inseam
    hip_level = max(0.52 * h, crotch + 0.05 * h)
    shoulder_a = max(shape.shoulder_width / 2, chest_a * 1.05)
    # (height of the ring, its half-width, its half-depth), bottom to top
    key = np.array(
        [
            (crotch, hips_a * 0.90, hips_b * 0.85),
            (crotch + 0.03 * h, hips_a * 0.98, hips_b * 0.95),
            (hip_level, hips_a, hips_b),
            (0.58 * h, (hips_a + waist_a) / 2, (hips_b + waist_b) / 2),
            (0.62 * h, waist_a, waist_b),
            (0.67 * h, (waist_a + chest_a) / 2, (waist_b + chest_b) / 2),
            (0.72 * h, chest_a, chest_b),
            (0.775 * h, (chest_a + shoulder_a) / 2, chest_b * 0.92),
            (0.805 * h, shoulder_a, chest_b * 0.75),
            (0.822 * h, shoulder_a * 0.55, chest_b * 0.55),
            (0.835 * h, neck_r * 1.9, neck_r * 1.6),
        ]
    )
    levels = np.linspace(key[0, 0], key[-1, 0], 20)
    widths = _smooth(_smooth(np.interp(levels, key[:, 0], key[:, 1])))
    depths = _smooth(_smooth(np.interp(levels, key[:, 0], key[:, 2])))
    return _loft(_along_y(levels), widths, depths)


def _neck_and_head(shape: BodyShape) -> list[tuple[np.ndarray, np.ndarray]]:
    h = shape.height
    neck_r = shape.neck / (2 * math.pi)
    levels = np.linspace(0.828 * h, 0.885 * h, 4)
    neck = _loft(_along_y(levels, z=0.004 * h), np.full(4, neck_r), np.full(4, neck_r * 0.95))
    centre, rx, ry, rz = 0.935 * h, 0.045 * h, 0.067 * h, 0.056 * h
    phi = np.linspace(-math.pi / 2 + 0.12, math.pi / 2 - 0.12, 17)
    head = _loft(_along_y(centre + ry * np.sin(phi), z=0.008 * h), rx * np.cos(phi), rz * np.cos(phi))
    return [neck, head]


def _legs(shape: BodyShape) -> list[tuple[np.ndarray, np.ndarray]]:
    h = shape.height
    hips_a = _half_width(shape.hips, _HIPS_DEPTH)
    thigh_r = 0.0891 * shape.hips  # a thigh is about 56% of the hips
    top, ankle = shape.inseam + 0.04 * h, 0.045 * h
    fraction = np.array([1.0, 0.84, 0.50, 0.28, 0.10, 0.0])
    radius = thigh_r * np.array([1.0, 0.92, 0.62, 0.55, 0.38, 0.33])
    parts = []
    for side in (-1.0, 1.0):
        x = side * hips_a * np.array([0.50, 0.49, 0.46, 0.44, 0.43, 0.42])
        centres = np.stack([x, ankle + fraction * (top - ankle), np.zeros(6)], axis=1)
        parts.append(_loft(centres, radius, radius * 0.97))
        foot_x, foot_y = x[-1], 0.03 * h
        z = np.array([-0.035, 0.02, 0.08, 0.12]) * h
        foot = np.stack([np.full(4, foot_x), np.full(4, foot_y), z], axis=1)
        parts.append(_loft(foot, np.array([0.016, 0.019, 0.02, 0.014]) * h, np.array([0.024, 0.026, 0.018, 0.009]) * h))
    return parts


def _arms(shape: BodyShape) -> list[tuple[np.ndarray, np.ndarray]]:
    h = shape.height
    angle = math.radians(10.0)  # the arms hang a little away from the body, as on a shop mannequin
    parts = []
    for side in (-1.0, 1.0):
        shoulder = np.array([side * (shape.shoulder_width / 2 - 2.5), 0.812 * h, 0.0])  # tucked under the shoulder line
        direction = np.array([side * math.sin(angle), -math.cos(angle), 0.0])
        t = np.array([0.0, 0.25, 0.53, 0.80, 1.0])
        centres = shoulder + t[:, None] * shape.arm_length * direction
        centres[:, 2] += np.array([0.0, 0.005, 0.015, 0.010, 0.005]) * h
        radius = 0.027 * h * np.array([1.15, 0.95, 0.78, 0.66, 0.46])
        parts.append(_loft(centres, radius, radius * 0.95))
        wrist = centres[-1]
        hand = wrist + np.array([0.0, 0.03, 0.06, 0.085])[:, None] * h * direction
        parts.append(
            _loft(hand, np.array([0.7, 1.0, 0.9, 0.5]) * 0.018 * h, np.array([0.7, 1.0, 0.9, 0.5]) * 0.009 * h)
        )
    return parts


def build_geometry(shape: BodyShape) -> Geometry:
    """The whole figure: torso, neck, head, legs with feet, arms with hands, as one set of triangles in metres."""
    parts = [_torso(shape), *_neck_and_head(shape), *_legs(shape), *_arms(shape)]
    vertices, faces, offset = [], [], 0
    for part_vertices, part_faces in parts:
        vertices.append(part_vertices)
        faces.append(part_faces + offset)
        offset += len(part_vertices)
    metres = np.vstack(vertices) * 0.01
    metres[:, 1] -= metres[:, 1].min()  # the soles of the feet are on y = 0 exactly
    return Geometry(vertices=metres, faces=np.vstack(faces))
