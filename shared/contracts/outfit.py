"""Validate the backend wire format before Pydantic can coerce input types.

Only contract types are generated. Correlation, version compatibility and
success/failure consistency are worker boundary rules, maintained here.
"""

from __future__ import annotations

import json
import re
from datetime import timezone
from pathlib import Path
from typing import TypeVar

from jsonschema import Draft7Validator, FormatChecker
from pydantic import BaseModel, ValidationError

from shared.contracts.generated import (
    JobEnvelope,
    OutfitRecommendData,
    OutfitRecommendResult,
    ResultEnvelope,
)

_ARTIFACT = json.loads(Path(__file__).with_name("platform.schema.json").read_text())
CONTRACT_VERSION: str = _ARTIFACT["contractVersion"]
OUTFIT_QUEUE = "outfit"
OUTFIT_JOB_TYPE = "outfit:recommend"
_SEMVER = re.compile(
    r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
    r"(?:-(?:0|[1-9][0-9]*|[0-9]*[A-Za-z-][0-9A-Za-z-]*)"
    r"(?:\.(?:0|[1-9][0-9]*|[0-9]*[A-Za-z-][0-9A-Za-z-]*))*)?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?"
)
_FORMAT_CHECKER = FormatChecker()
if "date-time" not in _FORMAT_CHECKER.checkers:
    raise RuntimeError(
        "Install requirements.txt to enable contract date-time validation"
    )
_VALIDATORS = {
    name: Draft7Validator(_ARTIFACT["schemas"][name], format_checker=_FORMAT_CHECKER)
    for name in (
        "jobEnvelope",
        "resultEnvelope",
        "outfitRecommendData",
        "outfitRecommendResult",
    )
}
_Model = TypeVar("_Model", bound=BaseModel)


class ContractValidationError(ValueError):
    """A queue message does not satisfy the pinned contract or boundary rules."""


class ContractVersionMismatchError(ContractValidationError):
    """The message has an invalid version or an unsupported contract major."""


class OutfitJob(JobEnvelope):
    """Specialize the generated envelope without duplicating the payload shape."""

    data: OutfitRecommendData


class OutfitJobResult(ResultEnvelope):
    """Specialize the result envelope for successful or failed outfit jobs."""

    result: OutfitRecommendResult | None


def _validate(schema: str, payload: object) -> None:
    error = next(_VALIDATORS[schema].iter_errors(payload), None)
    if error is not None:
        path = ".".join(str(part) for part in error.absolute_path) or "<root>"
        # Do not include the raw value: snapshots contain private user context.
        raise ContractValidationError(
            f"{schema}.{path}: failed {error.validator} validation"
        )


def _check_version(version: str) -> None:
    match = _SEMVER.fullmatch(version)
    if match is None or match.group(1) != CONTRACT_VERSION.split(".")[0]:
        raise ContractVersionMismatchError(
            f"CONTRACT_VERSION_MISMATCH: expected major {CONTRACT_VERSION.split('.')[0]}"
        )


def _check_job_id(actual: str, expected: str | None) -> None:
    if expected is not None and actual != expected:
        raise ContractValidationError("Envelope jobId does not match the BullMQ job id")


def _check_json(payload: object) -> None:
    try:
        json.dumps(payload, allow_nan=False)
    except (TypeError, ValueError):
        raise ContractValidationError(
            "Message must contain finite JSON values"
        ) from None


def _parse(model: type[_Model], payload: object) -> _Model:
    try:
        return model.model_validate(payload)
    except ValidationError as error:
        detail = error.errors(include_input=False, include_url=False)[0]
        path = ".".join(str(part) for part in detail["loc"])
        raise ContractValidationError(
            f"{path}: failed {detail['type']} validation"
        ) from None


def parse_outfit_job(
    payload: object, *, expected_job_id: str | None = None
) -> OutfitJob:
    """Parse the entire BullMQ job.data envelope, not just its nested data."""
    _check_json(payload)
    _validate("jobEnvelope", payload)
    envelope = _parse(JobEnvelope, payload)
    _check_version(envelope.contract_version)
    _check_job_id(envelope.job_id, expected_job_id)
    _validate("outfitRecommendData", envelope.data)
    return _parse(OutfitJob, payload)


def parse_outfit_result(
    payload: object, *, expected_job_id: str | None = None
) -> OutfitJobResult:
    """Validate result shape and terminal-state consistency before delivery."""
    _check_json(payload)
    _validate("resultEnvelope", payload)
    envelope = _parse(ResultEnvelope, payload)
    _check_version(envelope.contract_version)
    _check_job_id(envelope.job_id, expected_job_id)
    if envelope.type != OUTFIT_JOB_TYPE:
        raise ContractValidationError("Result type must be outfit:recommend")
    if envelope.finished_at < envelope.started_at:
        raise ContractValidationError("finishedAt must not precede startedAt")
    if envelope.status == "COMPLETED":
        if envelope.error is not None:
            raise ContractValidationError("COMPLETED result must have error=null")
        _validate("outfitRecommendResult", envelope.result)
    elif envelope.result is not None or envelope.error is None:
        raise ContractValidationError(
            "FAILED result must have result=null and an error"
        )
    return _parse(OutfitJobResult, payload)


def serialize_outfit_result(result: OutfitJobResult) -> dict[str, object]:
    """Produce a JSON-safe camelCase dictionary to return from a BullMQ handler."""
    payload = result.model_dump(mode="json", by_alias=True)
    validated = parse_outfit_result(payload)
    # The backend's Zod datetime() fields require UTC Z timestamps. The exported
    # JSON Schema format also accepts offsets, so normalize before sending.
    payload["startedAt"] = (
        validated.started_at.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    )
    payload["finishedAt"] = (
        validated.finished_at.astimezone(timezone.utc)
        .isoformat()
        .replace("+00:00", "Z")
    )
    return payload
