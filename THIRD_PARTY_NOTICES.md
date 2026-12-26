# Third-party notices

Séréndeva's own code is proprietary (`LICENSE`). It uses the software and models below under their own licences. This list is kept by hand; where something was not checked it says so.

## Models

| Model | Use | Status | Licence |
|---|---|---|---|
| **FashionCLIP** | garment classification | adapter in this repository | MIT |
| **BiRefNet** (`ZhengPeng7/BiRefNet_512x512`, ONNX export by `onnx-community`) | background removal, the default (decision 0003) | adapter in this repository | MIT, Copyright (c) 2024 ZhengPeng; the training data's licences were **not checked** |
| **U2-Net** (U²-Netp weights) | background removal, the fallback | adapter in this repository | Apache-2.0 |
| **MediaPipe** pose landmarker (`pose_landmarker_lite.task`) | body proportions for the avatar | adapter in this repository (BL-109) | Apache-2.0 expected; the model card was **not read**, so this is unchecked |

Not in use, and not allowed for a commercial product: IDM-VTON (CC BY-NC-SA, non-commercial) is only a candidate for a later try-on provider.

## Data

The platform repository credits MET Norway for the weather data it uses (CC BY 4.0). This repository does not fetch weather itself.

## Images

No photographs are committed to this repository; tests use synthetic images. Photographs of real people are never committed.

## Software dependencies

The Python packages in `requirements.txt` are under their own licences, recorded in each package (`pip-licenses` prints them). New with the avatar: `trimesh` (MIT) builds the mannequin's `.glb`; `mediapipe` (Apache-2.0, `requirements-ai.txt`) brings `opencv-contrib-python` (Apache-2.0).
