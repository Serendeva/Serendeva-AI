"""The real FashionCLIP model (opt-in): runs only when its pinned files are in MODEL_WEIGHTS_DIR.

    MODEL_WEIGHTS_DIR=weights python -m pytest tests/worker/test_fashion_clip_real.py

Skipped in CI and anywhere the ~610 MB model is absent. Checks what the fake-model tests cannot: that the
real files load, that encoding the sentences once gives the same scores as the model's own full run, and
that a real answer is valid for the contract.
"""
from __future__ import annotations

import io
import os

import numpy as np
import pytest
from PIL import Image, ImageDraw

from shared.contracts.generated import Classification
from worker.adapters.fashion_clip.weights import FASHION_CLIP
from worker.utils.model_weights import matches

WEIGHTS_DIR = os.environ.get("MODEL_WEIGHTS_DIR", "")
_FOLDER = FASHION_CLIP.folder(WEIGHTS_DIR) if WEIGHTS_DIR else None
pytestmark = pytest.mark.skipif(
    _FOLDER is None or not (_FOLDER / "model.onnx").is_file(),
    reason="FashionCLIP weights not present (set MODEL_WEIGHTS_DIR and run scripts/fetch_model_weights.py)",
)


@pytest.fixture(scope="module")
def model():  # noqa: ANN201
    from worker.adapters.fashion_clip.fashion_clip_classifier import FashionClipModel

    assert all(matches(_FOLDER / f.name, f) for f in FASHION_CLIP.files)  # type: ignore[operator]
    return FashionClipModel.load(WEIGHTS_DIR)


def trousers_png() -> bytes:
    """A crude pair of blue trousers on a transparent background."""
    image = Image.new("RGBA", (300, 500), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rectangle((60, 20, 240, 90), fill=(40, 70, 140, 255))  # waistband
    draw.polygon([(60, 90), (145, 90), (130, 480), (70, 480)], fill=(40, 70, 140, 255))  # left leg
    draw.polygon([(155, 90), (240, 90), (230, 480), (170, 480)], fill=(40, 70, 140, 255))  # right leg
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def test_sentences_encoded_once_score_exactly_like_the_models_own_full_run(model) -> None:  # noqa: ANN001
    pixels = model.prepare(trousers_png())
    ours = model.scores(pixels)
    ids, mask = model._tokens(_all_sentences())
    inputs = {"input_ids": ids, "attention_mask": mask, "pixel_values": pixels}
    (full,) = model._session.run(["logits_per_image"], inputs)
    np.testing.assert_allclose(ours, full[0], rtol=1e-3, atol=1e-2)


def test_a_real_answer_is_valid_for_the_contract(model) -> None:  # noqa: ANN001
    result = model.classify(trousers_png())
    Classification.model_validate({
        "category": result.category, "style": result.style, "primaryColor": "#28468C",
        "secondaryColor": None, "colorPalette": ["#28468C"], "fabric": result.fabric,
        "tags": list(result.tags), "confidence": result.confidence,
    })
    assert 0.0 <= result.confidence <= 1.0 and len(result.tags) == 1


def _all_sentences() -> list[str]:
    from worker.adapters.fashion_clip.labels import CATEGORY_LABELS, PROMPT, STYLE_LABELS

    return [PROMPT.format(label) for labels in CATEGORY_LABELS.values() for label in labels] + [
        PROMPT.format(text) for text in STYLE_LABELS.values()
    ]
