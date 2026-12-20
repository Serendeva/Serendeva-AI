"""GarmentClassifierPort backed by FashionCLIP 2.0, run locally with onnxruntime (no paid API, no upload).

How it decides (zero-shot, nothing is trained here): the model turns a photo into 512 numbers and a
sentence into 512 numbers, so that a photo and a sentence that mean the same thing get similar numbers.

* At load time, every label sentence from ``labels.py`` is encoded once and kept.
* Per garment, only the photo is encoded and compared with the stored sentences:
  - ``category``   the contract category whose labels together are most likely; that probability is the
                   ``confidence`` (the platform asks the user to confirm below 0.6). The scores are flattened
                   first (``CATEGORY_TEMPERATURE``) so that the model's overconfidence does not pass as certainty
  - ``tags``       the closest label inside that category ("jeans", "saree", ...)
  - ``style``      the closest style sentence, or None when no style is clearly ahead
  - ``fabric``     None: a photo does not show it reliably
  Colours are not decided here: the imaging adapter measures them from pixels.

The cut-out is cropped to the garment and put on a white square first: the model was trained on product
photos on white backgrounds, and padding (not cropping) keeps a long dress whole.

The model is loaded once (``FashionClipModel.load``) and shared; inference is CPU work, so the async
``classify`` hands it to ``run_blocking``. onnxruntime sessions are safe to call from several threads.
"""
from __future__ import annotations

import io
import json
import os
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, UnidentifiedImageError

from shared.exceptions import BackgroundRemovalError, ClassificationFailedError
from worker.adapters.fashion_clip.labels import (
    CATEGORY_LABELS,
    CATEGORY_TEMPERATURE,
    PROMPT,
    STYLE_LABELS,
    STYLE_MIN_PROBABILITY,
    tag_for,
)
from worker.adapters.fashion_clip.weights import FASHION_CLIP
from worker.ports.outbound.garment_classifier import GarmentClassification
from worker.utils.blocking import run_blocking
from worker.utils.model_weights import verify

MAX_PIXELS = 50_000_000  # same guard as the imaging adapter
_ALPHA_VISIBLE = 128  # pixels at least this opaque are garment; the rest is removed background
_END_OF_TEXT = "<|endoftext|>"  # CLIP pads with its end-of-text token
_MAX_TOKENS = 77  # CLIP's text length


def _softmax(scores: np.ndarray) -> np.ndarray:
    shifted = np.exp(scores - scores.max())
    return np.asarray(shifted / shifted.sum(), dtype=np.float64)


def _unit(vectors: np.ndarray) -> np.ndarray:
    return np.asarray(vectors / np.linalg.norm(vectors, axis=-1, keepdims=True), dtype=np.float64)


class FashionClipModel:
    """The loaded model and the pre-encoded label sentences. Blocking calls: build once, share."""

    def __init__(self, session: Any, tokenizer: Any, preprocessing: dict[str, Any]) -> None:
        self._session = session
        self._tokenizer = tokenizer
        self._size = int(preprocessing["crop_size"]["height"])
        self._rescale = float(preprocessing["rescale_factor"])
        self._mean = np.array(preprocessing["image_mean"], dtype=np.float32)
        self._std = np.array(preprocessing["image_std"], dtype=np.float32)

        self._labels = [(category, label) for category, labels in CATEGORY_LABELS.items() for label in labels]
        self._styles = list(STYLE_LABELS)
        sentences = [PROMPT.format(label) for _, label in self._labels]
        sentences += [PROMPT.format(STYLE_LABELS[style]) for style in self._styles]
        self._text, self._scale = self._encode_sentences(sentences)
        # The exported model always takes some text with the photo; one short sentence keeps that cheap.
        self._one_ids, self._one_mask = self._tokens([PROMPT.format("clothing")])

    @classmethod
    def load(cls, weights_dir: str | Path, *, threads: int = 0) -> FashionClipModel:
        """Check the pinned files (ConfigurationError if wrong or missing), then load them.

        ``threads=0`` lets onnxruntime pick; a smaller number caps the CPU one inference may use.
        """
        # No usage telemetry leaves the worker. The variable must be set before onnxruntime is first
        # imported (Dockerfile.worker sets it too); the call covers an import that happened earlier.
        os.environ.setdefault("ORT_DISABLE_TELEMETRY", "1")
        import onnxruntime  # imported lazily: unit tests and the other job types never need it
        from tokenizers import Tokenizer

        onnxruntime.disable_telemetry_events()
        folder = verify(FASHION_CLIP, weights_dir)
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = threads
        session = onnxruntime.InferenceSession(
            str(folder / "model.onnx"), sess_options=options, providers=["CPUExecutionProvider"]
        )
        tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
        tokenizer.enable_padding(pad_id=tokenizer.token_to_id(_END_OF_TEXT), pad_token=_END_OF_TEXT)
        tokenizer.enable_truncation(max_length=_MAX_TOKENS)
        preprocessing = json.loads((folder / "preprocessor_config.json").read_text(encoding="utf-8"))
        return cls(session, tokenizer, preprocessing)

    # ── load-time work ───────────────────────────────────────────────────────

    def _tokens(self, sentences: list[str]) -> tuple[np.ndarray, np.ndarray]:
        encoded = self._tokenizer.encode_batch(sentences)
        ids = np.array([e.ids for e in encoded], dtype=np.int64)
        mask = np.array([e.attention_mask for e in encoded], dtype=np.int64)
        return ids, mask

    def _encode_sentences(self, sentences: list[str]) -> tuple[np.ndarray, float]:
        """Unit vectors for every sentence, plus the model's own scale for turning similarity into scores.

        The scale is read back from the model's full output instead of being hard-coded (it is ~100).
        """
        ids, mask = self._tokens(sentences)
        blank = np.zeros((1, 3, self._size, self._size), dtype=np.float32)
        text, image, logits = self._session.run(
            ["text_embeds", "image_embeds", "logits_per_image"],
            {"input_ids": ids, "attention_mask": mask, "pixel_values": blank},
        )
        text = _unit(np.asarray(text, dtype=np.float32))
        cosine = (text @ _unit(np.asarray(image, dtype=np.float32))[0]).astype(np.float64)
        logits = np.asarray(logits, dtype=np.float64)[0]
        scale = float(cosine @ logits / (cosine @ cosine))  # least-squares fit of logits = scale * cosine
        return text, scale

    # ── per garment ──────────────────────────────────────────────────────────

    def prepare(self, cutout_png: bytes) -> np.ndarray:
        """Cut-out bytes -> the model's input: garment cropped, centred on a white square, normalised."""
        try:
            image = Image.open(io.BytesIO(cutout_png))
            if image.width * image.height > MAX_PIXELS:  # header only; nothing decoded yet
                raise BackgroundRemovalError("The cut-out is too large to process")
            image.load()
        except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
            raise BackgroundRemovalError("The cut-out could not be read") from None

        rgba = image.convert("RGBA")
        visible = rgba.getchannel("A").point(lambda alpha: 255 if alpha >= _ALPHA_VISIBLE else 0)
        box = visible.getbbox()
        if box is None:
            raise BackgroundRemovalError("The cut-out has no visible pixels")
        rgba = rgba.crop(box)
        on_white = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        on_white.alpha_composite(rgba)
        garment = on_white.convert("RGB")

        side = max(garment.size)
        square = Image.new("RGB", (side, side), (255, 255, 255))
        square.paste(garment, ((side - garment.width) // 2, (side - garment.height) // 2))
        square = square.resize((self._size, self._size), Image.Resampling.BICUBIC)

        pixels = np.asarray(square, dtype=np.float32) * self._rescale
        pixels = (pixels - self._mean) / self._std
        return pixels.transpose(2, 0, 1)[None]  # (1, 3, size, size)

    def scores(self, pixels: np.ndarray) -> np.ndarray:
        """One score per stored sentence (label sentences first, then style sentences)."""
        (image,) = self._session.run(
            ["image_embeds"], {"input_ids": self._one_ids, "attention_mask": self._one_mask, "pixel_values": pixels}
        )
        image = np.asarray(image, dtype=np.float64)[0]
        norm = float(np.linalg.norm(image))
        if not np.isfinite(norm) or norm == 0.0:
            raise ClassificationFailedError("The classifier returned no usable answer")
        return np.asarray(self._scale * (self._text.astype(np.float64) @ (image / norm)), dtype=np.float64)

    def classify(self, cutout_png: bytes) -> GarmentClassification:
        scores = self.scores(self.prepare(cutout_png))
        label_probabilities = _softmax(scores[: len(self._labels)] / CATEGORY_TEMPERATURE)
        style_probabilities = _softmax(scores[len(self._labels):])

        by_category: dict[str, float] = {}
        for (category, _), probability in zip(self._labels, label_probabilities, strict=True):
            by_category[category] = by_category.get(category, 0.0) + float(probability)
        category = max(by_category, key=by_category.__getitem__)
        closest = max(
            (i for i, (c, _) in enumerate(self._labels) if c == category), key=lambda i: label_probabilities[i]
        )
        best_style = int(style_probabilities.argmax())
        style = self._styles[best_style] if style_probabilities[best_style] >= STYLE_MIN_PROBABILITY else None

        return GarmentClassification(
            category=category,
            style=style,
            fabric=None,
            tags=(tag_for(self._labels[closest][1]),),
            confidence=round(min(1.0, max(0.0, by_category[category])), 4),
        )


class FashionClipClassifier:
    """The async adapter the handler uses."""

    def __init__(self, model: FashionClipModel, *, timeout_s: float = 20.0) -> None:
        self._model = model
        self._timeout_s = timeout_s

    @property
    def model_version(self) -> str:
        return FASHION_CLIP.label

    async def classify(self, cutout_png: bytes) -> GarmentClassification:
        return await run_blocking(self._model.classify, cutout_png, timeout_s=self._timeout_s)
