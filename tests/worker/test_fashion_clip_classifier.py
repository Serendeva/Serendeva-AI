"""The FashionCLIP adapter's own logic, on a fake model: offline, no weights, no onnxruntime.

The fake model gives every sentence its own direction (a one-hot vector), and a photo is "like" the
sentences we say it is like, so every expected answer can be worked out by hand. The real model is
exercised in test_fashion_clip_real.py (opt-in) and scripts/evaluate_garment_classifier.py.
"""
from __future__ import annotations

import asyncio
import io
import json
import typing
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from shared.contracts import parse_result
from shared.contracts.generated import Classification
from shared.exceptions import BackgroundRemovalError, ClassificationFailedError
from worker.adapters.fashion_clip import fashion_clip_classifier as module
from worker.adapters.fashion_clip.fashion_clip_classifier import FashionClipClassifier, FashionClipModel
from worker.adapters.fashion_clip.labels import CATEGORY_LABELS, PROMPT, STYLE_LABELS, tag_for
from worker.jobs.dispatcher import JobDispatcher
from worker.jobs.garment_image import GarmentImagePipeline
from worker.jobs.handlers.garment_process import GarmentProcessHandler

# CLIP's real preprocessing values (preprocessor_config.json of the pinned revision).
PREPROCESSING = {
    "crop_size": {"height": 224, "width": 224},
    "rescale_factor": 1 / 255,
    "image_mean": [0.48145466, 0.4578275, 0.40821073],
    "image_std": [0.26862954, 0.26130258, 0.27577711],
}
SENTENCES = (
    [PROMPT.format(label) for labels in CATEGORY_LABELS.values() for label in labels]
    + [PROMPT.format(text) for text in STYLE_LABELS.values()]
    + [PROMPT.format("clothing")]
)
DIM = len(SENTENCES)


class Encoding:
    def __init__(self, index: int) -> None:
        self.ids, self.attention_mask = [index], [1]


class FakeTokenizer:
    def encode_batch(self, sentences: list[str]) -> list[Encoding]:
        return [Encoding(SENTENCES.index(sentence)) for sentence in sentences]


class FakeSession:
    """Answers like the exported CLIP model: unit-free embeddings and logits = 100 * cosine."""

    def __init__(self) -> None:
        self.image = np.ones(DIM, dtype=np.float32)  # what the next photo "looks like"
        self.calls: list[list[str]] = []

    def run(self, outputs: list[str], feed: dict[str, np.ndarray]) -> list[np.ndarray]:
        self.calls.append(outputs)
        assert feed["pixel_values"].shape == (1, 3, 224, 224)
        text = np.eye(DIM, dtype=np.float32)[feed["input_ids"][:, 0]]
        image = self.image[None]
        norm = np.linalg.norm(image)
        cosine = (image / norm) @ text.T if norm else np.zeros((1, len(text)), dtype=np.float32)
        values = {"text_embeds": text, "image_embeds": image, "logits_per_image": 100 * cosine}
        return [values[name] for name in outputs]


def looks_like(**weights: float) -> np.ndarray:
    """A photo embedding close to the given labels/styles, e.g. looks_like(jeans=1, CASUAL=1)."""
    vector = np.zeros(DIM, dtype=np.float32)
    for name, weight in weights.items():
        sentence = PROMPT.format(STYLE_LABELS.get(name, name.replace("_", " ")))
        vector[SENTENCES.index(sentence)] = weight
    return vector


def png(size: tuple[int, int] = (60, 80), colour: tuple[int, int, int, int] = (200, 30, 30, 255)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGBA", size, colour).save(buffer, format="PNG")
    return buffer.getvalue()


@pytest.fixture
def session() -> FakeSession:
    return FakeSession()


@pytest.fixture
def model(session: FakeSession) -> FashionClipModel:
    return FashionClipModel(session, FakeTokenizer(), PREPROCESSING)


# ── the label vocabulary against the contract ────────────────────────────────

def test_every_category_and_style_is_a_contract_value_and_every_category_has_labels() -> None:
    categories = typing.get_args(Classification.model_fields["category"].annotation)
    styles = typing.get_args(typing.get_args(Classification.model_fields["style"].annotation)[0])
    assert set(CATEGORY_LABELS) == set(categories)  # all eight, nothing invented
    assert set(STYLE_LABELS) <= set(styles)
    assert all(CATEGORY_LABELS[c] for c in CATEGORY_LABELS)


def test_labels_are_unique_and_become_clean_tags() -> None:
    labels = [label for group in CATEGORY_LABELS.values() for label in group]
    assert len(labels) == len(set(labels))  # a label in two categories would split its own score
    assert tag_for("a saree") == "saree" and tag_for("jeans") == "jeans" and tag_for("an apron") == "apron"
    assert all(tag_for(label) == tag_for(label).lower() for label in labels)


# ── loading ──────────────────────────────────────────────────────────────────

def test_sentences_are_encoded_once_at_load_and_photos_need_only_the_image_output(model, session) -> None:  # noqa: ANN001
    assert session.calls == [["text_embeds", "image_embeds", "logits_per_image"]]
    session.image = looks_like(jeans=1.0)
    model.classify(png())
    assert session.calls[-1] == ["image_embeds"]
    assert model._scale == pytest.approx(100.0)  # read back from the model, not hard-coded


def test_loading_without_the_weights_fails_clearly_with_telemetry_already_off(tmp_path, monkeypatch) -> None:  # noqa: ANN001
    from shared.exceptions import ConfigurationError

    monkeypatch.delenv("ORT_DISABLE_TELEMETRY", raising=False)
    with pytest.raises(ConfigurationError, match="fashion-clip@7e3ba62: model.onnx is missing"):
        FashionClipModel.load(tmp_path)
    assert module.os.environ["ORT_DISABLE_TELEMETRY"] == "1"


# ── deciding ─────────────────────────────────────────────────────────────────

def test_a_clear_photo_gets_its_category_tag_style_and_high_confidence(model, session) -> None:  # noqa: ANN001
    session.image = looks_like(**{"a saree": 1.0, "TRADITIONAL": 1.0})
    result = model.classify(png())
    assert (result.category, result.tags, result.style) == ("DRESS", ("saree",), "TRADITIONAL")
    assert result.confidence > 0.99 and result.fabric is None


def test_confidence_adds_up_the_labels_of_one_category(model, session) -> None:  # noqa: ANN001
    # Half t-shirt, half shirt: each label alone is ~0.5, but both are TOP, so TOP is ~1.0.
    session.image = looks_like(**{"a t-shirt": 1.0, "a shirt": 0.999})
    result = model.classify(png())
    assert result.category == "TOP" and result.confidence > 0.99
    assert result.tags == ("t-shirt",)  # the closest single label


def test_an_unsure_photo_is_still_answered_with_its_true_low_confidence(model, session) -> None:  # noqa: ANN001
    session.image = looks_like(**{"jeans": 1.0, "a dress": 1.0, "a jacket": 1.0})
    result = model.classify(png())
    assert result.confidence == pytest.approx(1 / 3, abs=0.01)  # the platform will ask the user


def test_a_close_call_is_flattened_so_the_platform_asks_instead_of_saving_it(model, session, monkeypatch) -> None:  # noqa: ANN001
    # Jeans just ahead of a dress. Raw, that lead is 0.74 and would be kept without asking; flattened it is below 0.6.
    session.image = looks_like(**{"jeans": 1.0, "a dress": 0.985})
    flattened = model.classify(png())
    assert flattened.category == "BOTTOM" and flattened.confidence < 0.6
    monkeypatch.setattr(module, "CATEGORY_TEMPERATURE", 1.0)
    assert model.classify(png()).confidence > 0.7  # the same photo without the flattening: trusted


def test_a_clear_lead_still_passes_the_platforms_trust_level_after_flattening(model, session) -> None:  # noqa: ANN001
    session.image = looks_like(**{"jeans": 1.0, "a dress": 0.7})
    assert model.classify(png()).confidence > 0.6


def test_no_style_is_sent_when_none_is_clearly_ahead(model, session) -> None:  # noqa: ANN001
    session.image = looks_like(jeans=1.0)  # says nothing about style: all eight equally likely
    assert model.classify(png()).style is None


def test_a_model_answer_without_direction_is_a_classification_failure(model, session) -> None:  # noqa: ANN001
    session.image = np.zeros(DIM, dtype=np.float32)
    with pytest.raises(ClassificationFailedError):
        model.classify(png())


# ── preparing the cut-out ────────────────────────────────────────────────────

def channel_values(rgb: tuple[int, int, int]) -> np.ndarray:
    return (np.array(rgb, dtype=np.float32) / 255 - PREPROCESSING["image_mean"]) / PREPROCESSING["image_std"]


def test_the_garment_is_cropped_out_of_the_transparency_and_centred_on_white(model) -> None:  # noqa: ANN001
    canvas = Image.new("RGBA", (300, 300), (0, 0, 0, 0))  # transparent "removed background"
    canvas.paste(Image.new("RGBA", (40, 80), (200, 30, 30, 255)), (10, 200))  # a tall garment in a corner
    buffer = io.BytesIO()
    canvas.save(buffer, format="PNG")
    pixels = model.prepare(buffer.getvalue())[0]  # (3, 224, 224)
    assert pixels.shape == (3, 224, 224)
    # cropped to 40x80, padded to an 80x80 white square: red in the middle, white at the sides
    np.testing.assert_allclose(pixels[:, 112, 112], channel_values((200, 30, 30)), atol=0.02)
    np.testing.assert_allclose(pixels[:, 112, 5], channel_values((255, 255, 255)), atol=0.02)
    # the black of the transparent pixels never reaches the model
    assert not np.allclose(pixels[:, 112, 5], channel_values((0, 0, 0)), atol=0.1)


def test_an_opaque_photo_is_used_whole(model) -> None:  # noqa: ANN001
    pixels = model.prepare(png(size=(100, 100), colour=(10, 120, 200, 255)))[0]
    np.testing.assert_allclose(pixels[:, 0, 0], channel_values((10, 120, 200)), atol=0.02)


@pytest.mark.parametrize(
    "cutout",
    [b"not an image", png(colour=(255, 0, 0, 0))],  # unreadable; fully transparent (nothing left)
    ids=["unreadable", "nothing-visible"],
)
def test_a_cutout_it_cannot_use_is_a_background_removal_failure(model, cutout: bytes) -> None:  # noqa: ANN001
    with pytest.raises(BackgroundRemovalError):
        model.prepare(cutout)


def test_an_oversized_cutout_is_refused_before_it_is_decoded(model, monkeypatch) -> None:  # noqa: ANN001
    monkeypatch.setattr(module, "MAX_PIXELS", 100)
    with pytest.raises(BackgroundRemovalError, match="too large"):
        model.prepare(png(size=(20, 20)))


# ── the async adapter and the pipeline ───────────────────────────────────────

async def test_classification_runs_off_the_event_loop_with_a_deadline() -> None:
    class Slow:
        def classify(self, cutout_png: bytes):  # noqa: ANN201
            import time

            time.sleep(0.5)

    with pytest.raises(TimeoutError):
        await FashionClipClassifier(Slow(), timeout_s=0.05).classify(b"x")  # type: ignore[arg-type]


async def test_its_answer_goes_through_the_real_handler_and_dispatcher_as_a_valid_platform_result(
    model, session  # noqa: ANN001
) -> None:
    fixtures = Path(__file__).parents[1] / "contracts/fixtures"
    job = json.loads((fixtures / "garment_process_job.json").read_text())
    cutout = png()

    class Store:
        objects = {job["data"]["originalImageKey"]: b"photo"}

        async def get_bytes(self, key: str) -> bytes:
            return self.objects[key]

        async def put_bytes(self, key: str, body: bytes, content_type: str) -> None:
            self.objects[key] = body

        async def delete(self, key: str) -> None: ...

    class Remover:
        async def remove_background(self, image: bytes) -> bytes:
            return cutout

    class Imaging:
        async def dominant_colors(self, cutout_png: bytes) -> tuple[str, ...]:
            return ("#C81E1E",)

        async def thumbnail_webp(self, cutout_png: bytes) -> bytes:
            return b"webp"

    session.image = looks_like(jeans=1.0, CASUAL=1.0)
    handler = GarmentProcessHandler(Store(), GarmentImagePipeline(Remover(), FashionClipClassifier(model), Imaging()))
    dispatcher = JobDispatcher([handler], worker_version="serendeva-ai@test")
    envelope = await dispatcher.process(job_name="garment:process", job_id=job["jobId"], data=job,
                                        attempts_made=0, max_attempts=3)
    parse_result(envelope, expected_job_id=job["jobId"])  # the platform's own validation
    classification = envelope["result"]["classification"]
    assert (classification["category"], classification["style"], classification["tags"]) == (
        "BOTTOM", "CASUAL", ["jeans"])
    assert classification["fabric"] is None and classification["primaryColor"] == "#C81E1E"


def test_the_adapter_reports_the_pinned_model_version(model) -> None:  # noqa: ANN001
    assert FashionClipClassifier(model).model_version == "fashion-clip@7e3ba62"
    assert asyncio.iscoroutinefunction(FashionClipClassifier.classify)
