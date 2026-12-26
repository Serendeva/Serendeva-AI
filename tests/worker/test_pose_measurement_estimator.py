"""Body measurements from MediaPipe landmarks: the rules around the model, with synthetic landmarks and a fake model.

The real model is covered by ``test_pose_real.py`` (opt-in). What is pinned here: a photo that does not show the whole
body is refused (even when MediaPipe says the cut-off feet are "visible"), the scale comes from the declared height,
and what a front photo cannot show is estimated and never claimed as measured.
"""

from __future__ import annotations

import io
from typing import Any

import numpy as np
import pytest
from PIL import Image

from shared.exceptions import ConfigurationError, LandmarkDetectionError
from worker.adapters.mediapipe import pose_measurement_estimator as module
from worker.adapters.mediapipe.pose_measurement_estimator import (
    ANKLE_HEIGHT,
    CONFIDENCE_CAP,
    L_ANKLE,
    L_ELBOW,
    L_HIP,
    L_SHOULDER,
    L_WRIST,
    NOSE,
    NOSE_HEIGHT,
    POINTS,
    R_ANKLE,
    R_ELBOW,
    R_HIP,
    R_SHOULDER,
    R_WRIST,
    Landmark,
    MediapipePoseEstimator,
    PoseLandmarkModel,
    check_whole_body,
    measure,
)
from worker.ports.outbound.body_measurement_estimator import BodyPhotos

HEIGHT_CM = 170.0
PX_PER_CM = 5.0
WIDTH_PX, HEIGHT_PX = 800, 1200


def standing_person(
    *, ankle_y: float = 1100.0, px_per_cm: float = PX_PER_CM, visibility: float = 0.95
) -> list[Landmark]:
    """33 landmarks of a person 170 cm tall: shoulders 39 cm apart, hip joints 29 cm apart, arms 56 cm long."""
    nose_y = ankle_y - (NOSE_HEIGHT - ANKLE_HEIGHT) * HEIGHT_CM * px_per_cm
    shoulder_y = nose_y + 0.095 * HEIGHT_CM * px_per_cm
    hip_y = ankle_y - (0.53 * HEIGHT_CM - ANKLE_HEIGHT * HEIGHT_CM) * px_per_cm
    points = [Landmark(0.5, 0.5, visibility, visibility) for _ in range(POINTS)]  # the unused ones
    cx = WIDTH_PX / 2

    def put(index: int, x_cm: float, y_px: float) -> None:
        points[index] = Landmark((cx + x_cm * px_per_cm) / WIDTH_PX, y_px / HEIGHT_PX, visibility, visibility)

    put(NOSE, 0, nose_y)
    for left, right, half_cm, y in (
        (L_SHOULDER, R_SHOULDER, 19.5, shoulder_y),
        (L_HIP, R_HIP, 14.5, hip_y),
        (L_ANKLE, R_ANKLE, 9.0, ankle_y),
    ):
        put(left, -half_cm, y)
        put(right, half_cm, y)
    for elbow, wrist, side in ((L_ELBOW, L_WRIST, -1), (R_ELBOW, R_WRIST, 1)):
        put(elbow, side * 21.5, shoulder_y + 30 * px_per_cm)
        put(wrist, side * 21.5, shoulder_y + 56 * px_per_cm)
    return points


# ── is the whole body in the photo? ──────────────────────────────────────────


def test_a_whole_body_passes() -> None:
    check_whole_body(standing_person())


def test_feet_cut_off_by_the_picture_are_refused_even_though_mediapipe_calls_them_visible() -> None:
    cut_off = standing_person()
    for index in (
        L_ANKLE,
        R_ANKLE,
    ):  # the real fixture: y 1.01 and 1.03, visibility 0.90 and 0.94, presence 0.44 and 0.31
        cut_off[index] = Landmark(cut_off[index].x, 1.012, 0.92, 0.9)
    with pytest.raises(LandmarkDetectionError, match="whole body"):
        check_whole_body(cut_off)


@pytest.mark.parametrize("field", ["visibility", "presence"])
def test_a_landmark_that_is_barely_seen_is_refused(field: str) -> None:
    person = standing_person()
    p = person[L_HIP]
    person[L_HIP] = Landmark(
        p.x, p.y, 0.2 if field == "visibility" else p.visibility, 0.2 if field == "presence" else p.presence
    )
    with pytest.raises(LandmarkDetectionError):
        check_whole_body(person)


@pytest.mark.parametrize("count", [0, 1, 32])
def test_no_pose_or_a_partial_one_is_no_body(count: int) -> None:
    with pytest.raises(LandmarkDetectionError):
        check_whole_body(standing_person()[:count])


def test_a_person_too_small_in_the_picture_is_refused() -> None:
    far_away = standing_person(px_per_cm=0.9, ankle_y=700.0)
    with pytest.raises(LandmarkDetectionError, match="too small"):
        measure(far_away, WIDTH_PX, HEIGHT_PX, HEIGHT_CM)


# ── the measurements ─────────────────────────────────────────────────────────


def test_measures_follow_the_landmarks_with_the_scale_from_the_declared_height() -> None:
    m = measure(standing_person(), WIDTH_PX, HEIGHT_PX, HEIGHT_CM).measurements
    assert m.height_cm == HEIGHT_CM
    assert m.shoulder_width_cm == pytest.approx(39.0, abs=0.5)
    assert m.arm_length_cm == pytest.approx(56.0, abs=0.5)
    assert m.inseam_cm == pytest.approx(0.53 * HEIGHT_CM - 0.06 * HEIGHT_CM, abs=1.0)


def test_the_circumferences_are_estimated_from_the_widths_and_land_in_a_human_range() -> None:
    m = measure(standing_person(), WIDTH_PX, HEIGHT_PX, HEIGHT_CM).measurements
    assert 85 < m.chest_cm < 105 and 85 < m.hips_cm < 105 and 70 < m.waist_cm < 92
    assert m.neck_circ_cm == pytest.approx(0.21 * HEIGHT_CM)


def test_a_noisy_circumference_is_pulled_towards_the_average_for_that_height() -> None:
    narrow = standing_person()
    for index, shift in ((L_HIP, 0.03), (R_HIP, -0.03)):  # hip joints much closer together than a real body's
        point = narrow[index]
        narrow[index] = Landmark(point.x + shift, point.y, point.visibility, point.presence)
    m = measure(narrow, WIDTH_PX, HEIGHT_PX, HEIGHT_CM).measurements
    raw = module.HIPS_PER_HIP_JOINT_WIDTH * (14.5 * 2 - 0.06 * WIDTH_PX / PX_PER_CM)  # what the width alone would say
    assert raw < 70 < m.hips_cm < module.AVERAGE_HIPS * HEIGHT_CM  # pulled up, but not all the way


def test_a_bigger_picture_of_the_same_person_gives_the_same_centimetres() -> None:
    near = measure(standing_person(px_per_cm=6.0, ankle_y=1150.0), WIDTH_PX, HEIGHT_PX, HEIGHT_CM).measurements
    far = measure(standing_person(px_per_cm=4.0, ankle_y=1050.0), WIDTH_PX, HEIGHT_PX, HEIGHT_CM).measurements
    assert near.shoulder_width_cm == pytest.approx(far.shoulder_width_cm, abs=0.5)


def test_confidence_is_capped_because_the_circumferences_are_estimates() -> None:
    assert measure(standing_person(visibility=1.0), WIDTH_PX, HEIGHT_PX, HEIGHT_CM).confidence <= CONFIDENCE_CAP


def test_without_a_declared_height_it_still_answers_but_says_so() -> None:
    estimate = measure(standing_person(), WIDTH_PX, HEIGHT_PX, None)
    assert (
        estimate.measurements.height_cm == module.DEFAULT_HEIGHT_CM
        and estimate.confidence == module.NO_HEIGHT_CONFIDENCE
    )


# ── reading the photo ────────────────────────────────────────────────────────


def jpeg(size: tuple[int, int], orientation: int | None = None) -> bytes:
    image, out = Image.new("RGB", size, (90, 120, 160)), io.BytesIO()
    exif = Image.Exif()
    if orientation:
        exif[0x0112] = orientation
    image.save(out, format="JPEG", exif=exif)
    return out.getvalue()


def test_a_phone_photo_is_turned_upright_by_its_exif_orientation() -> None:
    assert module._decode(jpeg((40, 20), orientation=6)).shape[:2] == (40, 20)  # stored sideways, shown upright
    assert module._decode(jpeg((40, 20))).shape[:2] == (20, 40)


def test_a_big_photo_is_shrunk_before_it_reaches_the_model() -> None:
    assert max(module._decode(jpeg((3000, 2000))).shape[:2]) == module.MAX_SIDE


@pytest.mark.parametrize("photo", [b"", b"not an image", b"\xff\xd8\xff"])
def test_an_unreadable_photo_is_no_body(photo: bytes) -> None:
    with pytest.raises(LandmarkDetectionError):
        module._decode(photo)


def test_an_oversized_photo_is_refused_before_it_is_decoded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(module, "MAX_PIXELS", 100)
    with pytest.raises(LandmarkDetectionError, match="too large"):
        module._decode(jpeg((40, 20)))


# ── the adapter, with a fake model ───────────────────────────────────────────


class FakeModel:
    def __init__(self, landmarks: list[Landmark]) -> None:
        self.landmarks, self.seen = landmarks, []

    def detect(self, rgb: np.ndarray) -> list[Landmark]:
        self.seen.append(rgb.shape)
        return self.landmarks


async def test_the_adapter_decodes_detects_and_measures() -> None:
    model = FakeModel(standing_person())
    estimate = await MediapipePoseEstimator(model).estimate(  # type: ignore[arg-type]
        BodyPhotos(front=jpeg((WIDTH_PX // 4, HEIGHT_PX // 4)), side=None),
        reference_object="NONE",
        declared_height_cm=HEIGHT_CM,
    )
    assert model.seen == [(HEIGHT_PX // 4, WIDTH_PX // 4, 3)]
    assert estimate.measurements.shoulder_width_cm == pytest.approx(39.0, abs=0.5)


async def test_a_photo_with_no_person_in_it_is_reported_as_such() -> None:
    adapter = MediapipePoseEstimator(FakeModel([]))  # type: ignore[arg-type]
    with pytest.raises(LandmarkDetectionError):
        await adapter.estimate(
            BodyPhotos(front=jpeg((40, 60)), side=None), reference_object="NONE", declared_height_cm=170
        )


def test_a_worker_without_the_pose_model_refuses_to_start(tmp_path: Any) -> None:
    with pytest.raises(ConfigurationError) as raised:
        PoseLandmarkModel.load(tmp_path)
    assert "pose-landmarker@" in str(raised.value) and str(tmp_path) not in str(raised.value)
