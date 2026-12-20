"""Run the MediaPipe pose landmarker on one image and print what it finds (BL-109 version spike, decision 0002).

Needs the packages of ``requirements-ai.txt`` and a ``pose_landmarker_lite.task`` file. It touches no network, which
is the point: run it with the network cut off (``docker run --network none``) to prove the photo stays in the process.

    python scripts/probe_pose_landmarker.py pose_landmarker_lite.task person.jpg

Use a photo you may share (CC0 or your own). Photos of real people are never committed to this repository.
"""

import resource
import sys
import time
from importlib.metadata import version

import mediapipe as mp
import numpy as np
from mediapipe.tasks import python as mp_tasks
from mediapipe.tasks.python import vision
from PIL import Image

KEY_LANDMARKS = {
    0: "nose",
    11: "left shoulder",
    12: "right shoulder",
    23: "left hip",
    24: "right hip",
    27: "left ankle",
    28: "right ankle",
}
BLANK_SIZE = 400
BLANK_GREY = 128


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    model, photo = argv
    print(f"mediapipe {version('mediapipe')}, numpy {np.__version__}, protobuf {version('protobuf')}")
    started = time.perf_counter()
    options = vision.PoseLandmarkerOptions(
        base_options=mp_tasks.BaseOptions(model_asset_path=model),
        running_mode=vision.RunningMode.IMAGE,
        num_poses=1,
    )
    landmarker = vision.PoseLandmarker.create_from_options(options)
    print(f"model loaded in {time.perf_counter() - started:.2f} s")
    try:
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.asarray(Image.open(photo).convert("RGB")))
        landmarker.detect(image)  # the first call is slower
        started = time.perf_counter()
        result = landmarker.detect(image)
        print(f"poses found: {len(result.pose_landmarks)}, inference {(time.perf_counter() - started) * 1000:.0f} ms")
        if result.pose_landmarks:
            points = result.pose_landmarks[0]
            outside = sum(not (0.0 <= p.x <= 1.0 and 0.0 <= p.y <= 1.0) for p in points)
            print(f"landmarks: {len(points)}, {outside} of them outside the picture")
            for index, label in KEY_LANDMARKS.items():
                p = points[index]
                print(
                    f"  {index:2} {label:15} x={p.x:.3f} y={p.y:.3f} "
                    f"visibility={p.visibility:.2f} presence={p.presence:.2f}"
                )
        blank = np.full((BLANK_SIZE, BLANK_SIZE, 3), BLANK_GREY, dtype=np.uint8)
        found = landmarker.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=blank)).pose_landmarks
        print(f"blank image, poses found: {len(found)}")
    finally:
        landmarker.close()
    print(f"peak memory {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024:.0f} MiB")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
