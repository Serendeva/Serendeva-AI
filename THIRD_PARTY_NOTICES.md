# Third-party notices

Séréndeva's own code is proprietary (`LICENSE`). It uses the software and models below under their own licences. This list is kept by hand; where something was not checked it says so.

## Models

| Model | Use | Status | Licence |
|---|---|---|---|
| **FashionCLIP** | garment classification | adapter in this repository | MIT |
| **U2-Net** (U²-Netp weights) | background removal | adapter in this repository | Apache-2.0 |
| **MediaPipe** pose landmarks | body proportions for the avatar | planned (BL-109, version still to be chosen) | Apache-2.0 |

Not in use, and not allowed for a commercial product: IDM-VTON (CC BY-NC-SA, non-commercial) is only a candidate for a later try-on provider.

## Data

The platform repository credits MET Norway for the weather data it uses (CC BY 4.0). This repository does not fetch weather itself.

## Images

No photographs are committed to this repository; tests use synthetic images. Photographs of real people are never committed.

## Software dependencies

The Python packages in `requirements.txt` are under their own licences, recorded in each package (`pip-licenses` prints them).
