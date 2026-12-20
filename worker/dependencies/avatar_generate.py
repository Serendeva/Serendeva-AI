"""Wires the `avatar:generate` handler: the object store, MediaPipe's pose landmarker, the mannequin builder and its
thumbnail renderer.

The pose model is loaded here, once, when the consumer is built (TECH_STACK.md §3.2, rule 5), never per job. A missing
or different model file, or an image built without ``INSTALL_AI=true`` (no mediapipe), stops the worker at that moment
with a ``ConfigurationError`` that names the problem, so a worker that cannot read a body photo never takes an avatar
job (the platform keeps it queued, and no pretend avatar is ever stored).
"""

from __future__ import annotations

from worker.adapters.mannequin.mannequin_mesh_builder import MannequinMeshBuilder
from worker.adapters.mannequin.thumbnail_renderer import MannequinThumbnailRenderer
from worker.adapters.mediapipe.pose_measurement_estimator import MediapipePoseEstimator, PoseLandmarkModel
from worker.config import settings
from worker.dependencies.object_store import get_object_store
from worker.jobs.handlers.avatar_generate import AvatarGenerateHandler
from worker.ports.outbound.body_measurement_estimator import BodyMeasurementEstimatorPort


def get_body_measurement_estimator() -> BodyMeasurementEstimatorPort:
    return MediapipePoseEstimator(PoseLandmarkModel.load(settings.MODEL_WEIGHTS_DIR))


def get_avatar_generate_handler() -> AvatarGenerateHandler:
    return AvatarGenerateHandler(
        get_object_store(),
        get_body_measurement_estimator(),
        MannequinMeshBuilder(),
        MannequinThumbnailRenderer(),
    )
