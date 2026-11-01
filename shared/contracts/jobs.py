"""Table-driven queue contract for every job type the platform sends to this repo.

One ``JobSpec`` per job type ties together the BullMQ queue, the job name, the JSON Schema names and
the generated Pydantic models. Adding a job type is a registry row, not new parsing code. Names follow
CONTRACTS_AND_EVENTS.md §2 and the platform's ``JOB_TYPES`` / ``QUEUE_NAMES``; a test pins them to the
vendored schema artifact so a rename on the platform side fails here, not in production.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from pydantic import BaseModel

from shared.contracts import generated as g
from shared.contracts.base import (
    ARTIFACT,
    CONTRACT_VERSION,
    ContractValidationError,
    check_job_id,
    check_json,
    check_version,
    convert,
    utc_z,
    validate,
)

# Worker error codes (CONTRACTS_AND_EVENTS.md §4.2), read from the artifact so they cannot drift.
WORKER_ERROR_CODES: tuple[str, ...] = tuple(ARTIFACT["schemas"]["workerErrorCodes"]["enum"])


@dataclass(frozen=True)
class JobSpec:
    job_type: str
    queue: str
    data_schema: str
    result_schema: str
    data_model: type[BaseModel]
    result_model: type[BaseModel]
    concurrency: int
    entity_field: str  # key inside ``data`` that names the entity the result is about

    def entity_id(self, data: object) -> str | None:
        value = getattr(data, self.entity_field, None)
        return value if isinstance(value, str) else None


# Concurrency per queue follows CONTRACTS_AND_EVENTS.md §2.1 (MVP, CPU-only droplet).
_SPECS = (
    JobSpec("garment:process", "garment", "garmentProcessData", "garmentProcessResult",
            g.GarmentProcessData, g.GarmentProcessResult, 2, "garment_id"),
    JobSpec("garment:generate-3d", "garment", "garmentGenerate3dData", "garmentGenerate3dResult",
            g.GarmentGenerate3dData, g.GarmentGenerate3dResult, 2, "garment_id"),
    JobSpec("body:measure", "body", "bodyMeasureData", "bodyMeasureResult",
            g.BodyMeasureData, g.BodyMeasureResult, 1, ""),
    JobSpec("avatar:generate", "avatar", "avatarGenerateData", "avatarGenerateResult",
            g.AvatarGenerateData, g.AvatarGenerateResult, 1, "avatar_id"),
    JobSpec("avatar:render-try-on", "avatar", "avatarRenderTryOnData", "avatarRenderTryOnResult",
            g.AvatarRenderTryOnData, g.AvatarRenderTryOnResult, 1, "outfit_id"),
    JobSpec("outfit:recommend", "outfit", "outfitRecommendData", "outfitRecommendResult",
            g.OutfitRecommendData, g.OutfitRecommendResult, 4, ""),
    JobSpec("catalog:process", "catalog", "catalogProcessData", "catalogProcessResult",
            g.CatalogProcessData, g.CatalogProcessResult, 2, "catalog_item_id"),
)
JOB_SPECS: dict[str, JobSpec] = {spec.job_type: spec for spec in _SPECS}

# Queue -> concurrency; the registry gives one value per queue.
QUEUE_CONCURRENCY: dict[str, int] = {}
for _spec in _SPECS:
    QUEUE_CONCURRENCY[_spec.queue] = max(QUEUE_CONCURRENCY.get(_spec.queue, 0), _spec.concurrency)


def job_types_for_queue(queue: str) -> tuple[str, ...]:
    return tuple(spec.job_type for spec in _SPECS if spec.queue == queue)


class UnknownJobTypeError(ContractValidationError):
    """The BullMQ job name is not a job type this repo consumes."""


@dataclass(frozen=True)
class ParsedJob:
    spec: JobSpec
    envelope: g.JobEnvelope
    data: Any  # the generated ``spec.data_model`` instance

    @property
    def entity_id(self) -> str | None:
        return self.spec.entity_id(self.data)


def spec_for(job_type: str) -> JobSpec:
    spec = JOB_SPECS.get(job_type)
    if spec is None:
        raise UnknownJobTypeError(f"Unsupported job type: {job_type}")
    return spec


def parse_job(job_type: str, payload: object, *, expected_job_id: str | None = None) -> ParsedJob:
    """Validate the whole BullMQ ``job.data`` envelope and its job-type-specific ``data``.

    ``job_type`` is the BullMQ job *name*; the input envelope carries no ``type`` field.
    """
    spec = spec_for(job_type)
    check_json(payload)
    validate("jobEnvelope", payload)
    envelope = convert(g.JobEnvelope, payload)
    check_version(envelope.contract_version)
    check_job_id(envelope.job_id, expected_job_id)
    validate(spec.data_schema, envelope.data)
    return ParsedJob(spec=spec, envelope=envelope, data=convert(spec.data_model, envelope.data))


def build_result(
    job: ParsedJob,
    *,
    result: BaseModel | dict[str, Any],
    started_at: datetime,
    finished_at: datetime,
    worker_version: str,
) -> dict[str, Any]:
    """A COMPLETED result envelope, validated, as the JSON-safe dict BullMQ should store."""
    body = result.model_dump(mode="json", by_alias=True) if isinstance(result, BaseModel) else result
    return _finish(
        {
            "contractVersion": CONTRACT_VERSION,
            "jobId": job.envelope.job_id,
            "type": job.spec.job_type,
            "status": "COMPLETED",
            "entityId": job.entity_id,
            "result": body,
            "error": None,
            "startedAt": utc_z(started_at),
            "finishedAt": utc_z(finished_at),
            "workerVersion": worker_version,
        },
        job.spec,
    )


def build_failure(
    *,
    job_id: str,
    job_type: str,
    entity_id: str | None,
    code: str,
    message: str,
    retryable: bool,
    started_at: datetime,
    finished_at: datetime,
    worker_version: str,
) -> dict[str, Any]:
    """A FAILED result envelope. ``message`` must not contain user data (it reaches logs and the DB)."""
    return _finish(
        {
            "contractVersion": CONTRACT_VERSION,
            "jobId": job_id,
            "type": job_type,
            "status": "FAILED",
            "entityId": entity_id,
            "result": None,
            "error": {"code": code, "message": message, "retryable": retryable},
            "startedAt": utc_z(started_at),
            "finishedAt": utc_z(finished_at),
            "workerVersion": worker_version,
        },
        JOB_SPECS.get(job_type),
    )


def parse_result(payload: object, *, expected_job_id: str | None = None) -> g.ResultEnvelope:
    """Validate a result envelope: shape, version, id, terminal-state consistency, per-type result."""
    check_json(payload)
    validate("resultEnvelope", payload)
    envelope = convert(g.ResultEnvelope, payload)
    check_version(envelope.contract_version)
    check_job_id(envelope.job_id, expected_job_id)
    spec = spec_for(envelope.type)
    if envelope.finished_at < envelope.started_at:
        raise ContractValidationError("finishedAt must not precede startedAt")
    if envelope.status == "COMPLETED":
        if envelope.error is not None:
            raise ContractValidationError("COMPLETED result must have error=null")
        validate(spec.result_schema, envelope.result)
    elif envelope.result is not None or envelope.error is None:
        raise ContractValidationError("FAILED result must have result=null and an error")
    return envelope


def _finish(payload: dict[str, Any], spec: JobSpec | None) -> dict[str, Any]:
    if spec is None:
        # A job we could not even classify still gets a schema-valid failure envelope.
        check_json(payload)
        validate("resultEnvelope", payload)
        return payload
    parse_result(payload)
    return payload
