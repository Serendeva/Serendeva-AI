"""catalog:process with fake store/remover/classifier/imaging, driven through the real dispatcher.

Offline: no R2, no model, no network. The dispatcher is the real one, so the codes asserted here are
exactly what the platform would read. The job is the contract-only fixture: no platform producer exists
yet (BL-054), so nothing confirms the platform will send exactly this shape.
"""
from __future__ import annotations

import copy
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from shared.contracts import parse_result
from shared.exceptions import BackgroundRemovalError, ClassificationFailedError, ImageDownloadError
from worker.jobs.dispatcher import JobDispatcher
from worker.jobs.errors import RetryableJobError
from worker.jobs.garment_image import GarmentImagePipeline
from worker.jobs.handlers.catalog_process import CatalogProcessHandler
from worker.ports.outbound.garment_classifier import GarmentClassification

FIXTURES = Path(__file__).parents[1] / "contracts/fixtures"
JOB = json.loads((FIXTURES / "catalog_process_job.json").read_text())
NOW = datetime(2026, 12, 28, 10, 0, tzinfo=UTC)
FOLDER = "vendors/vendor_demo/catalog/catalog_item_demo"
ORIGINAL_KEY = f"{FOLDER}/original.jpg"

ORIGINAL, CUTOUT, THUMB = b"original-jpeg", b"cutout-png", b"thumb-webp"
GOOD = GarmentClassification("TOP", "SMART_CASUAL", "linen", ("long-sleeve",), 0.88)


class Store:
    def __init__(self, *, missing: bool = False) -> None:
        self.objects = {ORIGINAL_KEY: ORIGINAL}
        self.missing, self.reads, self.writes = missing, [], []  # writes: (key, content_type) in order

    async def get_bytes(self, key: str) -> bytes:
        self.reads.append(key)
        if self.missing or key not in self.objects:
            raise ImageDownloadError("not found")
        return self.objects[key]

    async def put_bytes(self, key: str, body: bytes, content_type: str) -> None:
        self.writes.append((key, content_type))
        self.objects[key] = body

    async def delete(self, key: str) -> None:
        self.objects.pop(key, None)


class Remover:
    def __init__(self, outcome: object = CUTOUT) -> None:
        self.outcome, self.seen = outcome, []

    async def remove_background(self, image: bytes) -> bytes:
        self.seen.append(image)
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome  # type: ignore[return-value]


class Classifier:
    def __init__(self, outcome: object = GOOD) -> None:
        self.outcome, self.seen = outcome, []

    async def classify(self, cutout_png: bytes) -> GarmentClassification:
        self.seen.append(cutout_png)
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome  # type: ignore[return-value]


class Imaging:
    def __init__(self, colours: tuple[str, ...] = ("#FFFFFF",)) -> None:
        self.colours = colours

    async def dominant_colors(self, cutout_png: bytes) -> tuple[str, ...]:
        return self.colours

    async def thumbnail_webp(self, cutout_png: bytes) -> bytes:
        return THUMB


def build(*, store=None, remover=None, classifier=None, imaging=None):  # noqa: ANN001, ANN201
    store, remover = store or Store(), remover or Remover()
    classifier, imaging = classifier or Classifier(), imaging or Imaging()
    handler = CatalogProcessHandler(store, GarmentImagePipeline(remover, classifier, imaging))
    dispatcher = JobDispatcher([handler], worker_version="serendeva-ai@test", clock=lambda: NOW)
    return dispatcher, store, remover, classifier


async def run(dispatcher: JobDispatcher, payload: dict | None = None, *, attempts_made: int = 0) -> dict:
    payload = JOB if payload is None else payload
    return await dispatcher.process(job_name="catalog:process", job_id=payload["jobId"], data=payload,
                                    attempts_made=attempts_made, max_attempts=3)


async def test_success_writes_both_assets_in_the_catalog_folder_and_matches_the_contract_fixture() -> None:
    dispatcher, store, remover, classifier = build()
    envelope = await run(dispatcher)
    parse_result(envelope, expected_job_id=JOB["jobId"])  # the platform's own validation
    expected = json.loads((FIXTURES / "catalog_process_completed.json").read_text())
    assert envelope["status"] == "COMPLETED" and envelope["entityId"] == "catalog_item_demo"
    assert envelope["result"]["processedImageKey"] == expected["result"]["processedImageKey"]
    assert envelope["result"]["thumbnailKey"] == expected["result"]["thumbnailKey"]
    assert envelope["result"]["classification"] == expected["result"]["classification"] | {
        "tags": ["long-sleeve"]  # the fake classifier's tags; everything else equals the fixture
    }
    assert envelope["result"]["detectedMeasurements"] is None
    assert envelope["result"]["asset3d"] is None and envelope["result"]["extra"] == {}
    # processed.png first, thumb.webp last, with the right content types
    assert store.writes == [(f"{FOLDER}/processed.png", "image/png"), (f"{FOLDER}/thumb.webp", "image/webp")]
    assert store.objects[f"{FOLDER}/processed.png"] == CUTOUT
    # the classifier saw the cut-out, never the original photo
    assert remover.seen == [ORIGINAL] and classifier.seen == [CUTOUT]


async def test_vendor_hints_are_evidence_only_and_change_nothing() -> None:
    one, other = copy.deepcopy(JOB), copy.deepcopy(JOB)
    one["data"]["vendorHints"] = {
        "category": "FOOTWEAR", "style": "SPORTY", "primaryColor": "#FF0000", "tags": ["x"],
    }
    other["data"]["vendorHints"] = {
        "category": "TOP", "style": "FORMAL", "primaryColor": "#00FF00", "tags": [],
    }
    first, second = build(), build()
    assert (await run(first[0], one))["result"] == (await run(second[0], other))["result"]
    # the model saw only the cut-out; the hints never reached it
    assert first[3].seen == [CUTOUT]


async def test_a_3d_request_is_not_honoured_and_writes_no_asset() -> None:
    wants_3d = copy.deepcopy(JOB)
    wants_3d["data"]["options"] = {"generate3d": True}
    dispatcher, store, *_ = build()
    envelope = await run(dispatcher, wants_3d)
    assert envelope["status"] == "COMPLETED" and envelope["result"]["asset3d"] is None
    assert [key for key, _ in store.writes] == [f"{FOLDER}/processed.png", f"{FOLDER}/thumb.webp"]


async def test_rerun_is_idempotent_same_keys_same_content() -> None:
    dispatcher, store, *_ = build()
    first, second = await run(dispatcher), await run(dispatcher)
    assert first["result"] == second["result"]
    assert len(store.objects) == 3  # original + processed + thumb, nothing accumulates


@pytest.mark.parametrize(
    ("kwargs", "code"),
    [
        ({"store": Store(missing=True)}, "INPUT_ASSET_MISSING"),
        ({"remover": Remover(BackgroundRemovalError("empty cut-out"))}, "BG_REMOVAL_FAILED"),
        ({"imaging": Imaging(())}, "BG_REMOVAL_FAILED"),  # nothing visible after cut-out
        ({"classifier": Classifier(ClassificationFailedError("nothing usable"))}, "CLASSIFICATION_LOW_CONFIDENCE"),
        (
            {"classifier": Classifier(GarmentClassification("NOT_A_CATEGORY", None, None, (), 0.9))},
            "CLASSIFICATION_LOW_CONFIDENCE",
        ),
    ],
)
async def test_known_failures_return_a_coded_non_retryable_envelope_and_write_nothing(kwargs, code) -> None:  # noqa: ANN001
    dispatcher, store, *_ = build(**kwargs)
    envelope = await run(dispatcher)
    assert envelope["status"] == "FAILED" and envelope["result"] is None
    assert envelope["error"]["code"] == code and envelope["error"]["retryable"] is False
    assert envelope["entityId"] == "catalog_item_demo"
    assert store.writes == []  # no half-finished output


async def test_provider_outage_is_retried_not_reported_and_leaks_nothing() -> None:
    dispatcher, store, *_ = build(remover=Remover(RuntimeError("503 from https://provider/vendors/vendor_demo")))
    with pytest.raises(RetryableJobError) as raised:
        await run(dispatcher)
    assert "vendor_demo" not in str(raised.value) and "provider" not in str(raised.value)
    assert store.writes == []


@pytest.mark.parametrize(
    "key",
    [
        "vendors/another_vendor/catalog/catalog_item_demo/original.jpg",  # someone else's catalog
        "vendors/vendor_demo/catalog/another_item/original.jpg",  # someone else's item
        "vendors/vendor_demo/products/catalog_item_demo/original.jpg",
        "users/user_demo/garments/catalog_item_demo/original.jpg",  # a wardrobe folder is not a catalog folder
        "vendors/vendor_demo/catalog/catalog_item_demo/../x/original.jpg",
        "original.jpg",
    ],
)
async def test_an_original_outside_the_catalog_item_folder_is_refused_before_any_read(key: str) -> None:
    payload = copy.deepcopy(JOB)
    payload["data"]["originalImageKey"] = key
    dispatcher, store, *_ = build()
    envelope = await run(dispatcher, payload)
    assert envelope["error"]["code"] == "INPUT_ASSET_MISSING"
    assert store.reads == [] and store.writes == []


async def test_failure_messages_are_fixed_text_without_keys() -> None:
    dispatcher, *_ = build(remover=Remover(BackgroundRemovalError(f"bad pixels in {ORIGINAL_KEY}")))
    message = (await run(dispatcher))["error"]["message"]
    assert message == "The garment could not be separated from its background"
    assert ORIGINAL_KEY not in message
