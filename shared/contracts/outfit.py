"""Outfit-specific typed views over the shared boundary rules in ``base.py``.

Kept for the typed ``OutfitJob`` / ``OutfitJobResult`` models; the generic, table-driven entry points for
every job type (including this one) live in ``jobs.py``.
"""

from __future__ import annotations

from shared.contracts.base import (
    CONTRACT_VERSION,
    ContractValidationError,
    ContractVersionMismatchError,
    check_job_id,
    check_json,
    check_version,
    convert,
    utc_z,
    validate,
)
from shared.contracts.generated import (
    JobEnvelope,
    OutfitRecommendData,
    OutfitRecommendResult,
    ResultEnvelope,
)

__all__ = [
    "CONTRACT_VERSION",
    "OUTFIT_JOB_TYPE",
    "OUTFIT_QUEUE",
    "ContractValidationError",
    "ContractVersionMismatchError",
    "OutfitJob",
    "OutfitJobResult",
    "parse_outfit_job",
    "parse_outfit_result",
    "serialize_outfit_result",
]

OUTFIT_QUEUE = "outfit"
OUTFIT_JOB_TYPE = "outfit:recommend"


class OutfitJob(JobEnvelope):
    """Specialize the generated envelope without duplicating the payload shape."""

    data: OutfitRecommendData


class OutfitJobResult(ResultEnvelope):
    """Specialize the result envelope for successful or failed outfit jobs."""

    result: OutfitRecommendResult | None


def parse_outfit_job(payload: object, *, expected_job_id: str | None = None) -> OutfitJob:
    """Parse the entire BullMQ job.data envelope, not just its nested data."""
    check_json(payload)
    validate("jobEnvelope", payload)
    envelope = convert(JobEnvelope, payload)
    check_version(envelope.contract_version)
    check_job_id(envelope.job_id, expected_job_id)
    validate("outfitRecommendData", envelope.data)
    return convert(OutfitJob, payload)


def parse_outfit_result(payload: object, *, expected_job_id: str | None = None) -> OutfitJobResult:
    """Validate result shape and terminal-state consistency before delivery."""
    check_json(payload)
    validate("resultEnvelope", payload)
    envelope = convert(ResultEnvelope, payload)
    check_version(envelope.contract_version)
    check_job_id(envelope.job_id, expected_job_id)
    if envelope.type != OUTFIT_JOB_TYPE:
        raise ContractValidationError("Result type must be outfit:recommend")
    if envelope.finished_at < envelope.started_at:
        raise ContractValidationError("finishedAt must not precede startedAt")
    if envelope.status == "COMPLETED":
        if envelope.error is not None:
            raise ContractValidationError("COMPLETED result must have error=null")
        validate("outfitRecommendResult", envelope.result)
    elif envelope.result is not None or envelope.error is None:
        raise ContractValidationError("FAILED result must have result=null and an error")
    return convert(OutfitJobResult, payload)


def serialize_outfit_result(result: OutfitJobResult) -> dict[str, object]:
    """Produce a JSON-safe camelCase dictionary to return from a BullMQ handler."""
    payload = result.model_dump(mode="json", by_alias=True)
    validated = parse_outfit_result(payload)
    payload["startedAt"] = utc_z(validated.started_at)
    payload["finishedAt"] = utc_z(validated.finished_at)
    return payload
