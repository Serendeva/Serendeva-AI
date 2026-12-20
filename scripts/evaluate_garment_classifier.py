"""Run the real FashionCLIP classifier on a folder of garment photos and print what it decides.

For tuning ``worker/adapters/fashion_clip/labels.py``: run it, change a label, run it again, compare.
It uses the worker's own adapter (same preparation, same labels, same maths), not a copy.

    MODEL_WEIGHTS_DIR=weights python scripts/evaluate_garment_classifier.py ~/Desktop/garments

    # the way the pipeline does it: remove the background first (U2-Netp), then classify the cut-out
    MODEL_WEIGHTS_DIR=weights python scripts/evaluate_garment_classifier.py --cutout ~/Desktop/garments

Name a photo after its true category to get an accuracy count, e.g. ``DRESS_navy-maxi.webp`` or
``top-polo.jpg`` (the part before the first ``_`` or ``-``, any case). Other names are shown, not counted.
Photos are read locally and never leave the machine. Without ``--cutout`` the photos keep their background,
while the pipeline classifies the cut-out; with it the real background remover runs first, as in the pipeline
(a photo in which it finds no garment is listed as "no cut-out" and not counted).

Exit code: 0 the run completed, 2 the model files are missing or wrong.
"""
from __future__ import annotations

import asyncio
import io
import re
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))  # so `python scripts/evaluate_garment_classifier.py` works from the repo root

from PIL import Image, ImageOps  # noqa: E402

from shared.exceptions import BackgroundRemovalError, ConfigurationError, SerendevaException  # noqa: E402
from worker.adapters.fashion_clip.fashion_clip_classifier import FashionClipModel  # noqa: E402
from worker.adapters.fashion_clip.labels import CATEGORY_LABELS  # noqa: E402
from worker.adapters.u2netp.u2netp_background_remover import U2NetpBackgroundRemover  # noqa: E402
from worker.config import Settings  # noqa: E402

PHOTO_TYPES = {".jpg", ".jpeg", ".png", ".webp"}
# The platform keeps a category without asking from this confidence up (CLASSIFICATION_CONFIDENCE_THRESHOLD in
# Serendeva-Platform apps/api/src/modules/wardrobe/garment-result.handler.ts); below it the user confirms.
KEPT_FROM_CONFIDENCE = 0.6


def expected_category(name: str) -> str | None:
    prefix = re.split(r"[_\-\s.]", name, maxsplit=1)[0].upper()
    return prefix if prefix in CATEGORY_LABELS else None


def as_png(path: Path) -> bytes:
    """What the classifier receives in the pipeline is a PNG; upright, as the platform stores it."""
    buffer = io.BytesIO()
    ImageOps.exif_transpose(Image.open(path)).save(buffer, format="PNG")
    return buffer.getvalue()


def main(argv: list[str]) -> int:
    use_cutout = "--cutout" in argv
    folders = [a for a in argv if a != "--cutout"]
    if len(folders) != 1:
        print(__doc__)
        return 2
    photos = sorted(p for p in Path(folders[0]).expanduser().iterdir() if p.suffix.lower() in PHOTO_TYPES)
    started = time.perf_counter()
    try:
        weights_dir = Settings().MODEL_WEIGHTS_DIR
        model = FashionClipModel.load(weights_dir)
        remover = U2NetpBackgroundRemover.load(weights_dir) if use_cutout else None
    except ConfigurationError as error:
        print(error)
        return 2
    print(f"Model loaded in {time.perf_counter() - started:.1f}s, {len(photos)} photos\n")

    header = f"{'photo':34} {'category':11} {'conf':>5}  {'tag':14} {'style':13} {'ms':>5}  check"
    print(header)
    print("-" * len(header))
    right = counted = kept = kept_wrong = 0
    times: list[float] = []
    asked: Counter[str] = Counter()
    correct: Counter[str] = Counter()
    mistakes: list[str] = []
    for photo in photos:
        try:
            png = as_png(photo)
            if remover is not None:
                png = asyncio.run(remover.remove_background(png))
            t0 = time.perf_counter()
            result = model.classify(png)
            times.append((time.perf_counter() - t0) * 1000)
        except BackgroundRemovalError:
            print(f"{photo.name[:34]:34} no cut-out (no garment found)")
            continue
        except (OSError, SerendevaException) as error:
            print(f"{photo.name[:34]:34} skipped ({type(error).__name__})")
            continue
        expected = expected_category(photo.name)
        check = ""
        if expected:
            counted += 1
            asked[expected] += 1
            right += result.category == expected
            kept += result.confidence >= KEPT_FROM_CONFIDENCE
            kept_wrong += result.confidence >= KEPT_FROM_CONFIDENCE and result.category != expected
            correct[expected] += result.category == expected
            check = "ok" if result.category == expected else f"WRONG (is {expected})"
            if result.category != expected:
                mistakes.append(f"{photo.name}: is {expected}, said {result.category} ({result.confidence:.2f})")
        if result.confidence < KEPT_FROM_CONFIDENCE:
            check += "  (user confirms: below 0.6)"
        print(f"{photo.name[:34]:34} {result.category:11} {result.confidence:5.2f}  {result.tags[0][:14]:14} "
              f"{result.style or '-':13} {times[-1]:5.0f}  {check}")

    if times:
        print(f"\nAverage {sum(times) / len(times):.0f} ms per photo")
    if counted:
        print(f"Category right: {right}/{counted} of the photos named after their category")
        print(f"Saved without asking (confidence {KEPT_FROM_CONFIDENCE} or more): {kept}/{counted}, "
              f"of which wrong: {kept_wrong}")
        print(f"\n{'category':11} {'right':>9}")
        for category in CATEGORY_LABELS:
            if asked[category]:
                print(f"{category:11} {correct[category]:>4}/{asked[category]:<4}")
        if mistakes:
            print("\nWrong answers:")
            print("\n".join(f"  {line}" for line in mistakes))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
