"""The pinned BiRefNet file (manifest row in TECH_STACK.md §3.2).

BiRefNet by Peng Zheng et al. ("Bilateral Reference for High-Resolution Dichotomous Image Segmentation",
CAAI Artificial Intelligence Research 2024), MIT licence, code at https://github.com/ZhengPeng7/BiRefNet. The
checkpoint is ``ZhengPeng7/BiRefNet_512x512`` (trained at 512 x 512), used through its ONNX export
``onnx-community/BiRefNet_512x512-ONNX`` on Hugging Face (also MIT), pinned to a commit so no PyTorch is needed.
The SHA-256 is what the file at that commit hashed to when it was pinned (decision 0003).

940 MB in fp32, so it is mounted with the other large models, never baked into the image. Kept apart from the
adapter so the download script can read it without loading onnxruntime.
"""
from worker.utils.model_weights import ModelWeights, WeightsFile

REVISION = "b0b30aff33d009f6bcd7dacdc3cdcf2f8f42175b"

BIREFNET_512 = ModelWeights(
    model="birefnet-512",
    version=REVISION[:7],
    licence="MIT, Copyright (c) 2024 ZhengPeng",
    files=(
        WeightsFile(
            "model.onnx",
            f"https://huggingface.co/onnx-community/BiRefNet_512x512-ONNX/resolve/{REVISION}/onnx/model.onnx",
            "617a11ca04cb13a2817bfad605969b4a9a040fceedbaaa46348a3957f0f6c254",
            940_413_603,
        ),
    ),
)
