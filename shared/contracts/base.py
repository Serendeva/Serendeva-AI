"""Boundary rules shared by every job type: JSON Schema validation, version and id checks.

Generated Pydantic models give the typed view, but they coerce (``"5"`` becomes ``5``) and do not
encode which fields are required-but-nullable. Every message is therefore validated against the
platform's pinned JSON Schema first, then converted.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import TypeVar

from jsonschema import Draft7Validator, FormatChecker
from pydantic import BaseModel, ValidationError

ARTIFACT = json.loads(Path(__file__).with_name("platform.schema.json").read_text())
CONTRACT_VERSION: str = ARTIFACT["contractVersion"]
CONTRACT_MAJOR: str = CONTRACT_VERSION.split(".")[0]

_SEMVER = re.compile(
    r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
    r"(?:-(?:0|[1-9][0-9]*|[0-9]*[A-Za-z-][0-9A-Za-z-]*)"
    r"(?:\.(?:0|[1-9][0-9]*|[0-9]*[A-Za-z-][0-9A-Za-z-]*))*)?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?"
)
_FORMAT_CHECKER = FormatChecker()
if "date-time" not in _FORMAT_CHECKER.checkers:
    raise RuntimeError("Install requirements.txt to enable contract date-time validation")

_validators: dict[str, Draft7Validator] = {}
_Model = TypeVar("_Model", bound=BaseModel)


class ContractValidationError(ValueError):
    """A queue message does not satisfy the pinned contract or boundary rules."""


class ContractVersionMismatchError(ContractValidationError):
    """The message has an invalid version or an unsupported contract major."""


def validate(schema: str, payload: object) -> None:
    """Validate ``payload`` against a named schema of the artifact; never echoes raw values."""
    validator = _validators.get(schema)
    if validator is None:
        validator = Draft7Validator(ARTIFACT["schemas"][schema], format_checker=_FORMAT_CHECKER)
        _validators[schema] = validator
    error = next(validator.iter_errors(payload), None)
    if error is not None:
        path = ".".join(str(part) for part in error.absolute_path) or "<root>"
        # Do not include the raw value: snapshots contain private user context.
        raise ContractValidationError(f"{schema}.{path}: failed {error.validator} validation")


def check_version(version: str) -> None:
    match = _SEMVER.fullmatch(version)
    if match is None or match.group(1) != CONTRACT_MAJOR:
        raise ContractVersionMismatchError(f"CONTRACT_VERSION_MISMATCH: expected major {CONTRACT_MAJOR}")


def check_job_id(actual: str, expected: str | None) -> None:
    if expected is not None and actual != expected:
        raise ContractValidationError("Envelope jobId does not match the BullMQ job id")


def check_json(payload: object) -> None:
    try:
        json.dumps(payload, allow_nan=False)
    except (TypeError, ValueError):
        raise ContractValidationError("Message must contain finite JSON values") from None


def convert(model: type[_Model], payload: object) -> _Model:
    try:
        return model.model_validate(payload)
    except ValidationError as error:
        detail = error.errors(include_input=False, include_url=False)[0]
        path = ".".join(str(part) for part in detail["loc"])
        raise ContractValidationError(f"{path}: failed {detail['type']} validation") from None


def utc_z(moment: datetime) -> str:
    """The backend's Zod ``datetime()`` accepts only UTC ``Z`` timestamps."""
    return moment.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
