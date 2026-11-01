"""Retry protocol: what is returned, what is raised, and what the platform will see."""
from __future__ import annotations

import copy
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from shared.contracts import parse_result
from shared.contracts.generated import OutfitRecommendResult
from shared.exceptions import ImageDownloadError, JobFailedError
from worker.jobs.dispatcher import JobDispatcher
from worker.jobs.errors import PermanentJobError, RetryableJobError

FIXTURE = json.loads((Path(__file__).parents[1] / "contracts/fixtures/outfit_job.json").read_text())
NOW = datetime(2026, 11, 1, 10, 0, tzinfo=timezone.utc)


class Handler:
    job_type = "outfit:recommend"

    def __init__(self, outcome: object) -> None:
        self.outcome = outcome

    async def handle(self, job):  # noqa: ANN001
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


def dispatcher(outcome: object) -> JobDispatcher:
    return JobDispatcher([Handler(outcome)], worker_version="serendeva-ai@test", clock=lambda: NOW)


async def run(d: JobDispatcher, *, data=None, attempts_made=0, name="outfit:recommend", job_id=None):
    data = FIXTURE if data is None else data
    return await d.process(job_name=name, job_id=job_id or data["jobId"], data=data,
                           attempts_made=attempts_made, max_attempts=3)


OK = OutfitRecommendResult.model_validate({"outfits": [], "modelVersion": "fim-test"})


async def test_success_returns_a_valid_completed_envelope() -> None:
    envelope = await run(dispatcher(OK))
    assert envelope["status"] == "COMPLETED" and envelope["jobId"] == FIXTURE["jobId"]
    assert envelope["workerVersion"] == "serendeva-ai@test"
    assert envelope["startedAt"].endswith("Z")
    parse_result(envelope, expected_job_id=FIXTURE["jobId"])


async def test_non_retryable_failure_returns_a_coded_failed_envelope_without_retrying() -> None:
    envelope = await run(dispatcher(JobFailedError("LANDMARKS_NOT_FOUND", "no person", retryable=False)))
    assert envelope["status"] == "FAILED"
    assert envelope["error"] == {"code": "LANDMARKS_NOT_FOUND", "message": "no person", "retryable": False}
    assert envelope["result"] is None


async def test_retryable_failure_raises_so_bullmq_retries() -> None:
    with pytest.raises(RetryableJobError):
        await run(dispatcher(JobFailedError("MESH_GENERATION_FAILED", "x", retryable=True)))


async def test_retryable_failure_on_the_last_attempt_returns_the_coded_envelope() -> None:
    envelope = await run(dispatcher(JobFailedError("MESH_GENERATION_FAILED", "x", retryable=True)), attempts_made=2)
    assert envelope["error"]["code"] == "MESH_GENERATION_FAILED"


async def test_unexpected_error_is_retried_and_its_message_is_not_leaked() -> None:
    with pytest.raises(RetryableJobError) as raised:
        await run(dispatcher(RuntimeError("secret user value 42")))
    assert "secret" not in str(raised.value)


async def test_domain_exception_maps_to_a_contract_code_with_fixed_text() -> None:
    envelope = await run(dispatcher(ImageDownloadError("users/usr_1/garments/gar_1/original.jpg missing")))
    assert envelope["error"]["code"] == "INPUT_ASSET_MISSING"
    assert "usr_1" not in envelope["error"]["message"]


async def test_contract_major_mismatch_returns_the_documented_code() -> None:
    data = copy.deepcopy(FIXTURE)
    data["contractVersion"] = "9.0.0"
    envelope = await run(dispatcher(OK), data=data)
    assert envelope["error"]["code"] == "CONTRACT_VERSION_MISMATCH" and envelope["error"]["retryable"] is False


async def test_malformed_message_fails_permanently_without_echoing_values() -> None:
    data = copy.deepcopy(FIXTURE)
    data["data"]["constraints"]["maxResults"] = "5"
    with pytest.raises(PermanentJobError) as raised:
        await run(dispatcher(OK), data=data)
    assert "'5'" not in str(raised.value)


async def test_envelope_job_id_must_match_the_bullmq_job_id() -> None:
    with pytest.raises(PermanentJobError):
        await run(dispatcher(OK), job_id="job_someone_else")


async def test_job_type_without_a_handler_fails_permanently() -> None:
    with pytest.raises(PermanentJobError):
        await run(dispatcher(OK), name="garment:process")
