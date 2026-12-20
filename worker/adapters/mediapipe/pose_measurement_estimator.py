"""BodyMeasurementEstimatorPort backed by MediaPipe's pose landmarker, run locally: the photos never leave the process.

How it measures (decision 0002 and HANDLER_GUIDE.md §5.3):

* MediaPipe finds 33 body landmarks in the front photo. The photo must show the whole body: the head, shoulders, hips
  and ankles inside the picture and clearly visible. ``visibility`` alone is not trusted for this, because a cut-off
  foot still reports 0.9; the landmark has to be inside the frame as well.
* The scale comes from the **declared height**: the distance from the nose to the ankles is a known fraction of a
  person's height. Camera tilt and perspective are not corrected.
* Shoulder width and arm length are measured on the landmarks; the height and inseam follow from the scale. **The three
  circumferences (chest, waist, hips) and the neck are not measured**: a front photo cannot show depth, so they are
  estimated from the widths with average adult ratios, then pulled halfway towards the average for that height, because
  the landmark widths are noisy (on real photos the hip estimate alone came out 20 to 30 cm too small). The
  ``confidence`` is capped accordingly.

So this gives a mannequin with the person's proportions, not a tape measure. The user can type any measurement and it
takes precedence (the handler merges them). Nothing here is checked against real people yet (see the PR).
"""

from __future__ import annotations

import io
import math
import threading
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from shared.exceptions import ConfigurationError, LandmarkDetectionError
from worker.adapters.mediapipe.weights import POSE_LANDMARKER, POSE_MODEL_FILE
from worker.ports.outbound.body_measurement_estimator import BodyMeasurementEstimate, BodyMeasurements, BodyPhotos
from worker.utils.blocking import run_blocking
from worker.utils.model_weights import verify

MAX_PIXELS = 50_000_000  # same guard as the other image adapters
MAX_SIDE = 1280  # a bigger photo is shrunk first: the model works at 256 px anyway
_TIMEOUT_S = 30.0

# MediaPipe's 33-point pose: the indexes used here.
NOSE, L_SHOULDER, R_SHOULDER, L_ELBOW, R_ELBOW, L_WRIST, R_WRIST = 0, 11, 12, 13, 14, 15, 16
L_HIP, R_HIP, L_ANKLE, R_ANKLE = 23, 24, 27, 28
REQUIRED = (NOSE, L_SHOULDER, R_SHOULDER, L_ELBOW, R_ELBOW, L_WRIST, R_WRIST, L_HIP, R_HIP, L_ANKLE, R_ANKLE)
POINTS = 33
MIN_VISIBILITY = 0.5
MIN_PRESENCE = 0.5

# Average adult proportions, as fractions of the standing height.
NOSE_HEIGHT = 0.915  # nose tip above the floor
ANKLE_HEIGHT = 0.039  # ankle bone above the floor
CROTCH_BELOW_HIP_JOINT = 0.06
NECK_CIRCUMFERENCE = 0.21
# Circumferences from the front widths (adult averages; an estimate, not a measurement).
CHEST_PER_SHOULDER_WIDTH = 2.4
HIPS_PER_HIP_JOINT_WIDTH = 3.3
WAIST_PER_CHEST_AND_HIPS = 0.85
# The average circumferences, as fractions of the height, that the estimates above are pulled towards (the mannequin's
# own defaults, ``body_shape.py``). ESTIMATE_WEIGHT is how much of the final value is the photo's estimate.
# defaults, ``body_shape.py``). ESTIMATE_WEIGHT is how much of the final value is the photo's estimate.
AVERAGE_CHEST, AVERAGE_WAIST, AVERAGE_HIPS = 0.55, 0.46, 0.56
ESTIMATE_WEIGHT = 0.5
DEFAULT_HEIGHT_CM = 170.0
CONFIDENCE_CAP = 0.6  # circumferences are estimated, so this never claims more
NO_HEIGHT_CONFIDENCE = 0.3
MIN_BODY_SHARE = 0.25  # nose-to-ankle distance as a share of the picture's height; smaller is too small to measure


@dataclass(frozen=True)
class Landmark:
    x: float  # 0..1 across the picture
    y: float  # 0..1 down the picture
    visibility: float
    presence: float


def check_whole_body(landmarks: Sequence[Landmark]) -> None:
    """Raise LandmarkDetectionError unless every landmark needed is inside the picture and clearly seen."""
    if len(landmarks) != POINTS:
        raise LandmarkDetectionError("No body landmarks were found")
    for index in REQUIRED:
        point = landmarks[index]
        inside = 0.0 <= point.x <= 1.0 and 0.0 <= point.y <= 1.0
        if not inside or point.visibility < MIN_VISIBILITY or point.presence < MIN_PRESENCE:
            raise LandmarkDetectionError("The whole body is not visible in the photo")


def measure(
    landmarks: Sequence[Landmark], width_px: int, height_px: int, declared_height_cm: float | None
) -> BodyMeasurementEstimate:
    """Body measurements from the landmarks of one whole-body photo (see the module text for how)."""
    check_whole_body(landmarks)

    def dist(a: int, b: int) -> float:
        return math.hypot((landmarks[a].x - landmarks[b].x) * width_px, (landmarks[a].y - landmarks[b].y) * height_px)

    ankle_y = (landmarks[L_ANKLE].y + landmarks[R_ANKLE].y) / 2 * height_px
    hip_y = (landmarks[L_HIP].y + landmarks[R_HIP].y) / 2 * height_px
    body_px = ankle_y - landmarks[NOSE].y * height_px
    if body_px < MIN_BODY_SHARE * height_px:
        raise LandmarkDetectionError("The person is too small in the photo to measure")

    height = declared_height_cm if declared_height_cm else DEFAULT_HEIGHT_CM
    px_per_cm = body_px / ((NOSE_HEIGHT - ANKLE_HEIGHT) * height)

    shoulder_width = dist(L_SHOULDER, R_SHOULDER) / px_per_cm
    hip_joint_width = dist(L_HIP, R_HIP) / px_per_cm
    arm_length = (
        dist(L_SHOULDER, L_ELBOW) + dist(L_ELBOW, L_WRIST) + dist(R_SHOULDER, R_ELBOW) + dist(R_ELBOW, R_WRIST)
    ) / (2 * px_per_cm)
    hip_height = (ankle_y - hip_y) / px_per_cm + ANKLE_HEIGHT * height
    chest = _towards_average(CHEST_PER_SHOULDER_WIDTH * shoulder_width, AVERAGE_CHEST * height)
    hips = _towards_average(HIPS_PER_HIP_JOINT_WIDTH * hip_joint_width, AVERAGE_HIPS * height)

    seen = float(np.mean([landmarks[i].visibility for i in REQUIRED]))
    confidence = min(CONFIDENCE_CAP, seen * CONFIDENCE_CAP) if declared_height_cm else NO_HEIGHT_CONFIDENCE
    return BodyMeasurementEstimate(
        measurements=BodyMeasurements(
            height_cm=height,
            chest_cm=chest,
            waist_cm=_towards_average(WAIST_PER_CHEST_AND_HIPS * (chest + hips) / 2, AVERAGE_WAIST * height),
            hips_cm=hips,
            shoulder_width_cm=shoulder_width,
            arm_length_cm=arm_length,
            inseam_cm=hip_height - CROTCH_BELOW_HIP_JOINT * height,
            neck_circ_cm=NECK_CIRCUMFERENCE * height,
        ),
        confidence=round(confidence, 2),
        body_type=None,
    )


def _towards_average(estimate: float, average: float) -> float:
    return ESTIMATE_WEIGHT * estimate + (1 - ESTIMATE_WEIGHT) * average


class PoseLandmarkModel:
    """The loaded MediaPipe pose landmarker. One shared instance; calls are serialised with a lock."""

    def __init__(self, landmarker: Any, image_class: Any, image_format: Any) -> None:
        self._landmarker = landmarker
        self._image_class = image_class
        self._image_format = image_format
        self._lock = threading.Lock()

    @classmethod
    def load(cls, weights_dir: str | Path) -> PoseLandmarkModel:
        """Check the pinned model file (ConfigurationError if wrong or missing), then load it."""
        folder = verify(POSE_LANDMARKER, weights_dir)
        try:  # imported here: only a worker that takes avatar jobs needs mediapipe, and the default image has none
            import mediapipe as mp
            from mediapipe.tasks import python as mp_tasks
            from mediapipe.tasks.python import vision
        except ImportError:
            raise ConfigurationError(
                "mediapipe is not installed: build the worker image with INSTALL_AI=true (decision 0002)"
            ) from None
        options = vision.PoseLandmarkerOptions(
            base_options=mp_tasks.BaseOptions(model_asset_path=str(folder / POSE_MODEL_FILE)),
            running_mode=vision.RunningMode.IMAGE,
            num_poses=1,
        )
        return cls(vision.PoseLandmarker.create_from_options(options), mp.Image, mp.ImageFormat.SRGB)

    def detect(self, rgb: np.ndarray) -> list[Landmark]:
        with self._lock:
            result = self._landmarker.detect(self._image_class(image_format=self._image_format, data=rgb))
        if not result.pose_landmarks:
            return []
        return [Landmark(p.x, p.y, p.visibility, p.presence) for p in result.pose_landmarks[0]]

    def close(self) -> None:
        self._landmarker.close()


class MediapipePoseEstimator:
    """The async adapter the handler uses."""

    def __init__(self, model: PoseLandmarkModel, *, timeout_s: float = _TIMEOUT_S) -> None:
        self._model = model
        self._timeout_s = timeout_s

    async def estimate(
        self, photos: BodyPhotos, *, reference_object: str, declared_height_cm: float | None
    ) -> BodyMeasurementEstimate:
        # reference_object is part of the port (body:measure uses it); avatar photos carry none, scale is the height.
        return await run_blocking(self._estimate, photos.front, declared_height_cm, timeout_s=self._timeout_s)

    def _estimate(self, front: bytes, declared_height_cm: float | None) -> BodyMeasurementEstimate:
        rgb = _decode(front)
        height_px, width_px = rgb.shape[:2]
        return measure(self._model.detect(rgb), width_px, height_px, declared_height_cm)


def _decode(photo: bytes) -> np.ndarray:
    """The photo as RGB pixels, upright (phones store the rotation in EXIF) and no bigger than MAX_SIDE."""
    try:
        image = Image.open(io.BytesIO(photo))
        if image.width * image.height > MAX_PIXELS:  # header only; nothing decoded yet
            raise LandmarkDetectionError("The photo is too large to process")
        upright = ImageOps.exif_transpose(image) or image
        picture = upright.convert("RGB")
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise LandmarkDetectionError("The photo could not be read") from None
    picture.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
    return np.ascontiguousarray(np.asarray(picture, dtype=np.uint8))
