"""Validated queue contracts, separate from the existing direct HTTP DTOs."""

from shared.contracts.base import (
    CONTRACT_VERSION,
    ContractValidationError,
    ContractVersionMismatchError,
)
from shared.contracts.jobs import (
    JOB_SPECS,
    QUEUE_CONCURRENCY,
    WORKER_ERROR_CODES,
    JobSpec,
    ParsedJob,
    UnknownJobTypeError,
    build_failure,
    build_result,
    job_types_for_queue,
    parse_job,
    parse_result,
    spec_for,
)
from shared.contracts.outfit import (
    OUTFIT_JOB_TYPE,
    OUTFIT_QUEUE,
    OutfitJob,
    OutfitJobResult,
    parse_outfit_job,
    parse_outfit_result,
    serialize_outfit_result,
)

__all__ = [
    "CONTRACT_VERSION",
    "JOB_SPECS",
    "OUTFIT_JOB_TYPE",
    "OUTFIT_QUEUE",
    "QUEUE_CONCURRENCY",
    "WORKER_ERROR_CODES",
    "ContractValidationError",
    "ContractVersionMismatchError",
    "JobSpec",
    "OutfitJob",
    "OutfitJobResult",
    "ParsedJob",
    "UnknownJobTypeError",
    "build_failure",
    "build_result",
    "job_types_for_queue",
    "parse_job",
    "parse_outfit_job",
    "parse_outfit_result",
    "parse_result",
    "serialize_outfit_result",
    "spec_for",
]
