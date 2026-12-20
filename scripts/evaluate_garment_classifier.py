"""Run the real FashionCLIP classifier on a folder of garment photos and print what it decides.

For tuning ``worker/adapters/fashion_clip/labels.py``: run it, change a label, run it again, compare.
It uses the worker's own adapter (same preparation, same labels, same maths), not a copy.

    MODEL_WEIGHTS_DIR=weights python scripts/evaluate_garment_classifier.py ~/Desktop/garments

Name a photo after its true category to get an accuracy count, e.g. ``DRESS_navy-maxi.webp`` or
``top-polo.jpg`` (the part before the first ``_`` or ``-``, any case). Other names are shown, not counted.
Photos are read locally and never leave the machine. Photos still have their background here, while the
pipeline classifies the cut-out, so real results should be at least as good.

Exit code: 0 the run completed, 2 the model files are missing or wrong.
"""
from __future__ import annotations

import io
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))  # so `python scripts/evaluate_garment_classifier.py` works from the repo root

from PIL import Image, ImageOps  # noqa: E402

from shared.exceptions import ConfigurationError, SerendevaException  # noqa: E402
from worker.adapters.fashion_clip.fashion_clip_classifier import FashionClipModel  # noqa: E402
from worker.adapters.fashion_clip.labels import CATEGORY_LABELS  # noqa: E402
from worker.config import Settings  # noqa: E402

PHOTO_TYPES = {".jpg", ".jpeg", ".png", ".webp"}


def expected_category(name: str) -> str | None:
    prefix = re.split(r"[_\-\s.]", name, maxsplit=1)[0].upper()
    return prefix if prefix in CATEGORY_LABELS else None


def as_png(path: Path) -> bytes:
    """What the classifier receives in the pipeline is a PNG; upright, as the platform stores it."""
    buffer = io.BytesIO()
    ImageOps.exif_transpose(Image.open(path)).save(buffer, format="PNG")
    return buffer.getvalue()


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__)
        return 2
    photos = sorted(p for p in Path(argv[0]).expanduser().iterdir() if p.suffix.lower() in PHOTO_TYPES)
    started = time.perf_counter()
    try:
        model = FashionClipModel.load(Settings().MODEL_WEIGHTS_DIR)
    except ConfigurationError as error:
        print(error)
        return 2
    print(f"Model loaded in {time.perf_counter() - started:.1f}s, {len(photos)} photos\n")

    header = f"{'photo':34} {'category':11} {'conf':>5}  {'tag':14} {'style':13} {'ms':>5}  check"
    print(header)
    print("-" * len(header))
    right = counted = 0
    times: list[float] = []
    for photo in photos:
        try:
            png = as_png(photo)
            t0 = time.perf_counter()
            result = model.classify(png)
            times.append((time.perf_counter() - t0) * 1000)
        except (OSError, SerendevaException) as error:
            print(f"{photo.name[:34]:34} skipped ({type(error).__name__})")
            continue
        expected = expected_category(photo.name)
        check = ""
        if expected:
            counted += 1
            right += result.category == expected
            check = "ok" if result.category == expected else f"WRONG (is {expected})"
        if result.confidence < 0.6:
            check += "  (user confirms: below 0.6)"
        print(f"{photo.name[:34]:34} {result.category:11} {result.confidence:5.2f}  {result.tags[0][:14]:14} "
              f"{result.style or '-':13} {times[-1]:5.0f}  {check}")

    if times:
        print(f"\nAverage {sum(times) / len(times):.0f} ms per photo")
    if counted:
        print(f"Category right: {right}/{counted} of the photos named after their category")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
