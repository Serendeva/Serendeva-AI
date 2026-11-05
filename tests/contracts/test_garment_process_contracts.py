"""Platform-shaped `garment:process` payloads (see wardrobe.service.ts): the fixtures pin what the API sends."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from shared.contracts import ContractValidationError, parse_job, parse_result

FIXTURES = Path(__file__).with_name("fixtures")


def fixture(name: str) -> dict:
    return json.loads((FIXTURES / f"garment_process_{name}.json").read_text())


def test_platform_shaped_job_parses_with_the_garment_as_entity() -> None:
    payload = fixture("job")
    job = parse_job("garment:process", payload, expected_job_id=payload["jobId"])
    assert job.entity_id == "garment_demo_top"
    assert job.data.original_image_key.endswith("/original.jpg")
    assert job.data.options.generate3d is False


def test_job_without_options_defaults_to_no_3d() -> None:
    payload = fixture("job")
    del payload["data"]["options"]
    assert parse_job("garment:process", payload).data.options.generate3d is False


def test_job_without_an_original_image_key_is_rejected() -> None:
    payload = fixture("job")
    del payload["data"]["originalImageKey"]
    with pytest.raises(ContractValidationError):
        parse_job("garment:process", payload)


def test_completed_result_is_valid_and_keys_sit_in_the_garment_folder() -> None:
    job = fixture("job")
    result = fixture("completed")
    envelope = parse_result(result, expected_job_id=job["jobId"])
    folder = job["data"]["originalImageKey"].rsplit("/", 1)[0] + "/"
    assert envelope.result["processedImageKey"].startswith(folder)
    assert envelope.result["thumbnailKey"].startswith(folder)


def test_failed_result_carries_a_contract_error_code() -> None:
    envelope = parse_result(fixture("failed"))
    assert envelope.error is not None and envelope.error.code == "BG_REMOVAL_FAILED"
    assert envelope.error.retryable is False


@pytest.mark.parametrize("confidence", [-0.1, 1.1])
def test_classification_confidence_must_be_between_zero_and_one(confidence: float) -> None:
    payload = fixture("completed")
    payload["result"]["classification"]["confidence"] = confidence
    with pytest.raises(ContractValidationError):
        parse_result(payload)
