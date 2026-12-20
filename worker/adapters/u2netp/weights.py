"""The pinned U²-Netp file (manifest row in TECH_STACK.md §3.2).

U²-Netp is the 4.6 MB variant of U²-Net (Qin et al., "U²-Net: Going Deeper with Nested U-Structure for
Salient Object Detection", Pattern Recognition 2020; code and weights licensed Apache-2.0 in the U-2-Net
repository, https://github.com/xuebinqin/U-2-Net). The authors share the file through Google Drive, which
cannot be pinned, so the pinned source is the copy that the ``rembg`` project publishes as a GitHub release
asset (``v0.0.0``, uploaded 2022-11-24). Only the file is used: the ``rembg`` package is not a dependency.
The SHA-256 below is what that asset hashed to when it was pinned; a different file fails the check.

Not independently verified: that this file is byte for byte the authors' export, and that its licence is the
repository's (decision 0001, open question). Kept apart from the adapter so the download script can read it
without loading onnxruntime.
"""
from worker.utils.model_weights import ModelWeights, WeightsFile

U2NETP = ModelWeights(
    model="u2netp",
    version="309c846",
    licence="Apache-2.0 (the U-2-Net repository's licence; not checked against this copy)",
    files=(
        WeightsFile(
            "u2netp.onnx",
            "https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2netp.onnx",
            "309c8469258dda742793dce0ebea8e6dd393174f89934733ecc8b14c76f4ddd8",
            4_574_861,
        ),
    ),
)
