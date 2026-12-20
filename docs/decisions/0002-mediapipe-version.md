# 0002. MediaPipe version for the body scan (BL-109 version spike)

**Decided 2026-12-20**, the owner's half of BL-109 (the version spike; the adapter is Chamath's). It closes the open item in [decision 0001](0001-phase-1-providers-and-dependencies.md) ("`mediapipe`: approve, version open").

## Decision

**`mediapipe==1.5.0`**, installed as a normal dependency (no `--no-deps`), next to the base image's `numpy==2.5.4`. It lives in `requirements-ai.txt` and in the image only when `INSTALL_AI=true`; the default image does not change.

Four system libraries are needed and `python:3.12-slim` has none of them, so `Dockerfile.worker` installs them in the `INSTALL_AI` branch: `libegl1` and `libgles2` (MediaPipe's native library, `libmediapipe.so`, links `libEGL.so.1` and `libGLESv2.so.2`), `libgl1` and `libglib2.0-0` (the `opencv-contrib-python` that MediaPipe brings and imports at start-up).

`opencv-python-headless` and `open3d` are removed from `requirements-ai.txt`: two OpenCV packages share the `cv2` module and clash, and `open3d` was rejected in decision 0001 (`trimesh` replaces it, added by BL-110).

## Why not the others

| Option | Result |
|---|---|
| `mediapipe==0.10.18` (the old pin) | `pip install --dry-run` on top of the base image plans to **downgrade numpy from 2.5.4 to 1.26.4**, and to add jax, jaxlib, scipy, sentencepiece and protobuf 4. Installed after `requirements.txt` it would not fail, it would silently break the imaging adapter's numpy. Not run. |
| `1.5.0` with `opencv-contrib-python-headless` swapped in | Works, 130 MB smaller (1.65 GB against 1.78 GB), but `pip check` then reports `mediapipe 1.5.0 requires opencv-contrib-python, which is not installed`. A broken dependency record is a bad thing to hand the next person. Rejected. |
| `1.3.0` (the card's first try) | Not tried: `1.5.0` is the newest release today and passed, so there was nothing left to fall back from. |

## Proof

`docker build -f Dockerfile.worker --build-arg INSTALL_AI=true`, then the probe (`scripts/probe_pose_landmarker.py`) inside that image as the worker's own user (uid 10001) with **`--network none`**. Intel Core i7-13700H, CPU only, `pose_landmarker_lite.task`, one CC0 full-body photo from Wikimedia Commons (900 by 1260; not committed, photos of real people are never committed).

| Check | Result |
|---|---|
| `pip check` in the image | No broken requirements |
| Model loads from a local file, network off | Yes, 1.70 s the first time, 0.13 s once the file is in the OS cache |
| Landmarks on the fixture | 33, with `x`, `y`, `visibility` and `presence` |
| Inference | 25 to 76 ms over six runs (25 ms in the last, on an idle machine; 67 ms in the one before) |
| Image with no person (flat grey) | 0 poses, no error |
| Peak memory of the probe process | 200 MiB (the worker with its other models is not measured) |
| Image size | 862 MB default, **1.78 GB with `INSTALL_AI=true` (about 920 MB more)**: 460 MB of Python packages and about 200 MB for the EGL and GLES libraries (they pull in Mesa and LLVM) |
| Installed | mediapipe 1.5.0, numpy 2.5.4 (unchanged), protobuf 7.37.1, opencv-contrib-python 5.1.0.95, matplotlib 3.11.2 |

## For the adapter (Chamath, BL-109 part 2)

- **Use the Tasks API** (`mediapipe.tasks.python.vision.PoseLandmarker`), not `mp.solutions`.
- **The model file needs its row in the weights manifest** (BL-098), like FashionCLIP: `pose_landmarker_lite.task`, float16, 5,777,746 bytes, SHA-256 `59929e1d1ee95287735ddd833b19cf4ac46d29bc7afddbbf6753c459690d574a`, from `https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task`. Its licence was **not checked** (Apache-2.0 is expected; read the model card before shipping).
- **"The whole body is visible" cannot rest on `visibility`.** On the fixture the feet are cut off by the picture's bottom edge: both ankles have `y` of 1.011 and 1.025 (outside the picture) yet `visibility` 0.90 and 0.94, and `presence` 0.44 and 0.31. Check that the landmarks are inside `0..1` and use `presence`; 6 of the 33 landmarks were outside the picture here.
- **Call `landmarker.close()`** (use `try/finally`). Without it MediaPipe raises an `AttributeError` from `__del__` at interpreter exit.
- `MPLCONFIGDIR` is set in the image because the worker's user has no home directory and matplotlib (a MediaPipe dependency) warns about its cache path.
- MediaPipe prints `INFO` and `WARNING` lines from its native code to stderr at load (for example "Sparsity tensors may not yet be fully supported", repeated about 40 times). Harmless, but do not mistake them for failures, and do not treat them as log noise worth a bug.

## Not verified

- **One photo of one person.** No other poses, clothing, lighting, children, or two people in the picture (`num_poses` is 1; what the adapter should do with several is open).
- `pose_landmarker_lite` against `full` and `heavy` (accuracy for the proportions BL-110 needs): not compared.
- The model's licence, as above.
- Anything on ARM, or on a different CPU. The 25 to 76 ms is this laptop.
- The `INSTALL_AI=true` build is not in CI (the CI image job builds the default image). It was built by hand for this note.
