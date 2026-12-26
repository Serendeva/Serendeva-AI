"""The real MediaPipe pose model (opt-in): runs only when its pinned file and a photo are given.

    MODEL_WEIGHTS_DIR=weights POSE_TEST_PHOTO=/path/to/whole-body.jpg python -m pytest tests/worker/test_pose_real.py

Skipped in CI and wherever the model, mediapipe (``INSTALL_AI=true``) or the photo is absent. The photo is yours to
supply and is never committed: photos of real people stay out of this repository. It must show one whole standing
person, feet included.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from shared.exceptions import LandmarkDetectionError
from worker.adapters.mediapipe.pose_measurement_estimator import MediapipePoseEstimator, PoseLandmarkModel
from worker.adapters.mediapipe.weights import POSE_LANDMARKER
from worker.ports.outbound.body_measurement_estimator import BodyPhotos
from worker.utils.model_weights import matches

WEIGHTS_DIR = os.environ.get("MODEL_WEIGHTS_DIR", "")
PHOTO = os.environ.get("POSE_TEST_PHOTO", "")
_FILE = POSE_LANDMARKER.folder(WEIGHTS_DIR) / POSE_LANDMARKER.files[0].name if WEIGHTS_DIR else None
try:
    import mediapipe  # noqa: F401

    _HAS_MEDIAPIPE = True
except ImportError:
    _HAS_MEDIAPIPE = False
pytestmark = pytest.mark.skipif(
    _FILE is None or not _FILE.is_file() or not _HAS_MEDIAPIPE or not PHOTO or not Path(PHOTO).is_file(),
    reason="needs MODEL_WEIGHTS_DIR with the pose model, mediapipe and POSE_TEST_PHOTO",
)


@pytest.fixture(scope="module")
def estimator() -> MediapipePoseEstimator:
    return MediapipePoseEstimator(PoseLandmarkModel.load(WEIGHTS_DIR))


def test_the_pinned_file_is_the_one_on_disk() -> None:
    assert _FILE is not None and matches(_FILE, POSE_LANDMARKER.files[0])


async def test_a_real_whole_body_photo_gives_human_proportions(estimator: MediapipePoseEstimator) -> None:
    estimate = await estimator.estimate(
        BodyPhotos(Path(PHOTO).read_bytes(), None), reference_object="NONE", declared_height_cm=170
    )
    m = estimate.measurements
    assert 30 < m.shoulder_width_cm < 55 and 40 < m.arm_length_cm < 75 and 60 < m.inseam_cm < 95
    assert 0 < estimate.confidence <= 0.6


async def test_a_picture_with_no_person_is_no_body(estimator: MediapipePoseEstimator, tmp_path: Path) -> None:
    from PIL import Image

    blank = tmp_path / "blank.jpg"
    Image.new("RGB", (400, 600), (128, 128, 128)).save(blank)
    with pytest.raises(LandmarkDetectionError):
        await estimator.estimate(BodyPhotos(blank.read_bytes(), None), reference_object="NONE", declared_height_cm=170)
