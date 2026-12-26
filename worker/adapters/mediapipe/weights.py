"""The pinned MediaPipe pose model (manifest row in TECH_STACK.md §3.2), for the photo flow of `avatar:generate`.

``pose_landmarker_lite.task`` (float16, version 1) is Google's BlazePose-based pose landmarker, 5.8 MB. It is served
from a versioned path of Google's model bucket (``.../pose_landmarker_lite/float16/1/``), which does not change, and is
checked against the SHA-256 below, so a different file fails at start-up. The ``lite`` model was chosen for size and
speed; it has not been compared with ``full`` or ``heavy`` (decision 0002).

Not verified: the model's licence (Apache-2.0 is expected for MediaPipe's models; its model card was not read), so
THIRD_PARTY_NOTICES.md lists it as unchecked. Kept apart from the adapter so the download script can read it without
importing mediapipe.
"""

from worker.utils.model_weights import ModelWeights, WeightsFile

POSE_MODEL_FILE = "pose_landmarker_lite.task"

POSE_LANDMARKER = ModelWeights(
    model="pose-landmarker",
    version="lite-float16-1",
    licence="Apache-2.0 expected (MediaPipe's models); the model card was not read",
    files=(
        WeightsFile(
            POSE_MODEL_FILE,
            "https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task",
            "59929e1d1ee95287735ddd833b19cf4ac46d29bc7afddbbf6753c459690d574a",
            5_777_746,
        ),
    ),
)
