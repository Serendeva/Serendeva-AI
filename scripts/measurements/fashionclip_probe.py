"""Measurement-only FashionCLIP load and single-image inference probe."""

from __future__ import annotations

import argparse
import io
import math
import platform
import resource
import time
from pathlib import Path

import numpy as np
import onnxruntime as ort
import PIL
import tokenizers
from PIL import Image, ImageDraw

from worker.adapters.fashion_clip.fashion_clip_classifier import FashionClipModel


WEIGHTS_DIR = Path("/opt/serendeva/weights")


def _high_water_rss_mib() -> float | None:
    """Report this Linux process's cumulative ru_maxrss high-water mark in MiB."""
    try:
        high_water = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    except (AttributeError, OSError):
        return None
    # Linux reports KiB; macOS reports bytes. The experiment container is Linux.
    divisor = 1024 if platform.system() == "Linux" else 1024 * 1024
    return high_water / divisor


def _print_rss(label: str) -> None:
    value = _high_water_rss_mib()
    if value is None:
        print(f"Process high-water RSS {label}: unavailable")
    else:
        print(f"Process high-water RSS {label}: {value:.1f} MiB")


def _nonnegative_seconds(value: str) -> float:
    parsed = float(value)
    if not math.isfinite(parsed) or parsed < 0:
        raise argparse.ArgumentTypeError("must be a finite number greater than or equal to 0")
    return parsed


def _synthetic_transparent_png() -> bytes:
    """Build deterministic opaque garment-like shapes on a transparent RGBA canvas."""
    image = Image.new("RGBA", (320, 320), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.polygon(
        ((112, 56), (208, 56), (244, 116), (218, 136), (206, 112),
         (218, 258), (102, 258), (114, 112), (92, 136), (76, 116)),
        fill=(38, 96, 178, 255),
    )
    draw.rectangle((142, 136, 178, 258), fill=(225, 185, 74, 255))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the FashionCLIP measurement-only smoke test.")
    parser.add_argument(
        "--hold-after-load-seconds",
        type=_nonnegative_seconds,
        default=0,
        help="seconds to hold after model loading, before classification (default: 0)",
    )
    parser.add_argument(
        "--hold-seconds",
        type=_nonnegative_seconds,
        default=0,
        help="seconds to hold after classification (default: 0)",
    )
    args = parser.parse_args()

    print("FashionCLIP measurement-only smoke test; synthetic input, not garment-quality validation.")
    print(f"Python: {platform.python_version()}")
    print(f"NumPy: {np.__version__}")
    print(f"Pillow: {PIL.__version__}")
    print(f"ONNX Runtime: {ort.__version__}")
    print(f"tokenizers: {tokenizers.__version__}")
    print(f"Weights directory: {WEIGHTS_DIR}")

    png_bytes = _synthetic_transparent_png()
    print(f"Synthetic input: {len(png_bytes)} PNG bytes; RGBA with transparent background")

    _print_rss("before model loading (imports and input creation included)")
    load_started = time.perf_counter()
    model = FashionClipModel.load(WEIGHTS_DIR)
    load_seconds = time.perf_counter() - load_started
    print(f"Model loading duration: {load_seconds:.6f} seconds")

    # The adapter explicitly requests CPUExecutionProvider. Inspect the loaded session as well.
    providers = model._session.get_providers()
    print(f"Actual ONNX execution providers: {providers}")
    if providers != ["CPUExecutionProvider"]:
        raise RuntimeError(f"Expected CPUExecutionProvider only; got {providers}")
    _print_rss("after model loading and label pre-encoding")
    if args.hold_after_load_seconds:
        print(
            "Model-load hold begins now: keeping the process alive for "
            f"{args.hold_after_load_seconds:g} seconds before classification.",
            flush=True,
        )
        time.sleep(args.hold_after_load_seconds)

    inference_started = time.perf_counter()
    result = model.classify(png_bytes)
    inference_seconds = time.perf_counter() - inference_started
    print(f"Classification duration: {inference_seconds:.6f} seconds")
    print(f"Classification result: {result!r}")
    _print_rss("after classification")
    if args.hold_seconds:
        print(
            f"Post-classification hold begins now: keeping the process alive for {args.hold_seconds:g} seconds.",
            flush=True,
        )
        time.sleep(args.hold_seconds)
    print("FashionCLIP single-image smoke test passed.")


if __name__ == "__main__":
    main()
