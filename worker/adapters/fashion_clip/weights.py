"""The pinned FashionCLIP files (manifest row in TECH_STACK.md §3.2).

FashionCLIP 2.0 by Patrick John Chia et al., MIT licence (notice in THIRD_PARTY_NOTICES.md), published on
Hugging Face as ``patrickjohncyh/fashion-clip``. We use only the ready-made ONNX export, pinned to commit
``7e3ba62``, so no PyTorch is needed. The SHA-256 of ``model.onnx`` is the one Hugging Face publishes for
that file; the two small files were checked against Hugging Face's own hashes at that revision.

Kept apart from the classifier so the download script can read it without loading onnxruntime.
"""
from worker.utils.model_weights import ModelWeights, WeightsFile

REVISION = "7e3ba62ce16b379a1ab479346b66f192e76f51b7"
_BASE = f"https://huggingface.co/patrickjohncyh/fashion-clip/resolve/{REVISION}/onnx"

FASHION_CLIP = ModelWeights(
    model="fashion-clip",
    version=REVISION[:7],
    licence="MIT, Copyright (c) 2023 Patrick John Chia",
    files=(
        WeightsFile(
            "model.onnx",
            f"{_BASE}/model.onnx",
            "dc4c724479e49d1da9598969125353113a341bd4fd5a1dbc7d528d3f1545bba9",
            605_804_513,
        ),
        WeightsFile(
            "tokenizer.json",
            f"{_BASE}/tokenizer.json",
            "f7f3b7af117d467b58374797691a6438d3e6b9e9cef800dfd5dced7f697a90cd",
            2_224_119,
        ),
        WeightsFile(
            "preprocessor_config.json",
            f"{_BASE}/preprocessor_config.json",
            "5df7e578c37e907a431daf47fd592fc49fa50d23ed4c41285a0a34a58a9d2e06",
            468,
        ),
    ),
)
