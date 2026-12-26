"""CPU-only U²-Netp inference smoke test for the BL-151 measurement image."""

from __future__ import annotations

import argparse
import math
import time
from pathlib import Path
from typing import Sequence

import numpy as np
import onnxruntime as ort
from PIL import Image, ImageDraw


MODEL_PATH = Path("/opt/serendeva/weights/u2netp/v0.0.0/u2netp.onnx")
INPUT_SIZE = (320, 320)
MEAN = np.asarray((0.485, 0.456, 0.406), dtype=np.float32)
STD = np.asarray((0.229, 0.224, 0.225), dtype=np.float32)


def _fixed_dimension(value: object) -> int | None:
    """Return a concrete ONNX dimension, or None for a symbolic dimension."""
    return value if isinstance(value, int) and value > 0 else None


def _describe_shape(shape: Sequence[object]) -> str:
    return "[" + ", ".join(str(dimension) for dimension in shape) + "]"


def _make_input(input_shape: Sequence[object]) -> np.ndarray:
    if len(input_shape) != 4:
        raise RuntimeError(
            f"Expected a rank-4 NCHW model input; metadata reports {_describe_shape(input_shape)}"
        )

    batch, channels, height, width = input_shape
    for axis, metadata_value in enumerate(input_shape):
        if isinstance(metadata_value, str):
            label = metadata_value.lower()
            axis_labels = (
                ("batch",),
                ("channel",),
                ("height",),
                ("width",),
            )
            if any(word in label for word in ("batch", "channel", "height", "width")) and not any(
                word in label for word in axis_labels[axis]
            ):
                raise RuntimeError(
                    "Expected NCHW input axes; symbolic model metadata reports "
                    f"{_describe_shape(input_shape)}"
                )

    expected_fixed = (
        ("batch", batch, 1),
        ("channels", channels, 3),
        ("height", height, INPUT_SIZE[1]),
        ("width", width, INPUT_SIZE[0]),
    )
    for label, metadata_value, expected in expected_fixed:
        fixed = _fixed_dimension(metadata_value)
        if fixed is not None and fixed != expected:
            raise RuntimeError(
                f"U²-Netp metadata has fixed {label}={fixed}; probe expects {expected}"
            )

    image = Image.new("RGB", (480, 360), (32, 96, 160))
    draw = ImageDraw.Draw(image)
    draw.rectangle((72, 48, 408, 312), fill=(220, 180, 40))
    draw.ellipse((160, 72, 320, 288), fill=(190, 45, 80))
    resized = image.convert("RGB").resize(INPUT_SIZE, Image.Resampling.LANCZOS)

    pixels = np.asarray(resized)
    # Match upstream rembg U²-Netp BaseSession.normalize() preprocessing.
    denominator = max(float(pixels.max()), 1e-6)
    levels = np.arange(256, dtype=np.float64) / denominator
    normalized = np.empty(pixels.shape, dtype=np.float64)
    for channel in range(3):
        normalized[..., channel] = (
            levels[pixels[..., channel]] - float(MEAN[channel])
        ) / float(STD[channel])
    nchw = np.ascontiguousarray(normalized.transpose(2, 0, 1)[None, ...], dtype=np.float32)
    return nchw


def _positive_integer(value: str) -> int:
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return parsed


def _nonnegative_seconds(value: str) -> float:
    parsed = float(value)
    if not math.isfinite(parsed) or parsed < 0:
        raise argparse.ArgumentTypeError("must be a finite number greater than or equal to 0")
    return parsed


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the CPU-only U²-Netp inference smoke test.")
    parser.add_argument(
        "--iterations",
        type=_positive_integer,
        default=1,
        help="number of inferences to run (default: 1)",
    )
    parser.add_argument(
        "--hold-seconds",
        type=_nonnegative_seconds,
        default=0,
        help="seconds to keep the process alive after inference (default: 0)",
    )
    args = parser.parse_args()

    print("U²-Netp inference smoke test; not a garment-quality test or real garment:process job.")
    print(f"NumPy: {np.__version__}; Pillow: {Image.__version__}; ONNX Runtime: {ort.__version__}")

    available_providers = ort.get_available_providers()
    if "CPUExecutionProvider" not in available_providers:
        raise RuntimeError(
            "CPUExecutionProvider is unavailable; ONNX Runtime providers: "
            f"{available_providers}"
        )
    print(f"Available providers: {available_providers}")

    if not MODEL_PATH.is_file():
        raise FileNotFoundError(f"Expected baked U²-Netp model at {MODEL_PATH}")

    session = ort.InferenceSession(
        str(MODEL_PATH), providers=["CPUExecutionProvider"]
    )
    print(f"Session providers: {session.get_providers()}")
    if session.get_providers() != ["CPUExecutionProvider"]:
        raise RuntimeError(
            "Inference session did not select CPUExecutionProvider exclusively: "
            f"{session.get_providers()}"
        )

    inputs = session.get_inputs()
    outputs_metadata = session.get_outputs()
    if len(inputs) != 1:
        raise RuntimeError(f"Expected one model input; metadata reports {len(inputs)}")
    if not outputs_metadata:
        raise RuntimeError("Model metadata reports no outputs")

    model_input = inputs[0]
    print(
        "Model input metadata: "
        f"name={model_input.name!r}, type={model_input.type}, "
        f"shape={_describe_shape(model_input.shape)}"
    )
    print(
        "Model output metadata: "
        + "; ".join(
            f"name={item.name!r}, type={item.type}, shape={_describe_shape(item.shape)}"
            for item in outputs_metadata
        )
    )

    if model_input.type != "tensor(float)":
        raise RuntimeError(f"Expected float32 tensor input; metadata reports {model_input.type}")
    tensor = _make_input(model_input.shape)
    print(f"Input tensor shape: {tensor.shape}; dtype={tensor.dtype}")

    output_metadata = outputs_metadata[0]
    height = _fixed_dimension(output_metadata.shape[-2]) or INPUT_SIZE[1]
    width = _fixed_dimension(output_metadata.shape[-1]) or INPUT_SIZE[0]
    if (height, width) != (INPUT_SIZE[1], INPUT_SIZE[0]):
        raise RuntimeError(
            "The model's first output metadata does not match the proposed 320x320 "
            f"preprocessing: metadata={_describe_shape(output_metadata.shape)}"
        )
    print(f"Expected output spatial dimensions: {(height, width)}")

    total_inference_seconds = 0.0
    for iteration in range(1, args.iterations + 1):
        started = time.perf_counter()
        outputs = session.run(None, {model_input.name: tensor})
        iteration_seconds = time.perf_counter() - started
        total_inference_seconds += iteration_seconds
        if not outputs or outputs[0] is None:
            raise RuntimeError(f"Inference iteration {iteration} returned no first output tensor")

        result = np.asarray(outputs[0])
        output_shape = result.shape
        print(f"Inference {iteration}/{args.iterations}: {iteration_seconds:.6f} seconds")
        print(f"First output shape: {output_shape}; dtype={result.dtype}")
        if result.ndim < 2:
            raise RuntimeError(f"Expected output with spatial dimensions; received {output_shape}")
        if len(output_metadata.shape) != result.ndim:
            raise RuntimeError(
                "First output rank differs from its ONNX metadata: "
                f"metadata={_describe_shape(output_metadata.shape)}, actual={output_shape}"
            )
        if output_shape[-2:] != (height, width):
            raise RuntimeError(
                "First output spatial dimensions do not match metadata/probe expectation: "
                f"metadata={_describe_shape(output_metadata.shape)}, actual={output_shape}, "
                f"expected={(height, width)}"
            )
        if not np.isfinite(result).all():
            raise RuntimeError(f"Inference iteration {iteration} returned non-finite values")
        del outputs, result

    print(f"Inference iterations ran: {args.iterations}")
    print(f"Total inference time: {total_inference_seconds:.6f} seconds")
    if args.hold_seconds:
        print(
            f"Hold period begins now: keeping the process alive for {args.hold_seconds:g} seconds.",
            flush=True,
        )
        time.sleep(args.hold_seconds)
    print("Inference smoke test passed.")


if __name__ == "__main__":
    main()
