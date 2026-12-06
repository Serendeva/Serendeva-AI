"""Turns a BullMQ job into a contract result envelope, applying the platform's retry protocol.

Protocol (read from the platform's JobResultService, CONTRACTS_AND_EVENTS.md §4):
  * Returning an envelope completes the BullMQ job. The platform reads it as COMPLETED or FAILED, with
    the error code and `retryable` the worker chose.
  * Raising makes BullMQ retry. After the last attempt the platform records a generic WORKER_FAILED with
    the exception message, so on the LAST attempt a coded failure is returned instead of raised.
  * `retryable: false` is honoured by returning the FAILED envelope immediately (no BullMQ retry).
This module has no BullMQ import; the consumer maps its outcomes onto BullMQ.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from shared.contracts import (
    ContractValidationError,
    ContractVersionMismatchError,
    UnknownJobTypeError,
    build_failure,
    build_result,
    parse_job,
)
from shared.exceptions import (
    BackgroundRemovalError,
    BodyFittingError,
    ClassificationFailedError,
    ImageDownloadError,
    JobFailedError,
    LandmarkDetectionError,
    ReferenceObjectNotFoundError,
    SerendevaException,
)
from shared.logger import setup_logger
from worker.jobs.errors import PermanentJobError, RetryableJobError
from worker.jobs.handler import JobHandler

logger = setup_logger(__name__)

# Domain exceptions raised inside use cases/adapters -> the contract's worker error codes.
# The message is fixed text: exception strings from adapters can contain object keys or URLs.
_CODE_BY_EXCEPTION: tuple[tuple[type[SerendevaException], str, str], ...] = (
    (ImageDownloadError, "INPUT_ASSET_MISSING", "An input asset could not be read"),
    (BackgroundRemovalError, "BG_REMOVAL_FAILED", "The garment could not be separated from its background"),
    (ClassificationFailedError, "CLASSIFICATION_LOW_CONFIDENCE", "The garment could not be classified"),
    (LandmarkDetectionError, "LANDMARKS_NOT_FOUND", "No body landmarks were found"),
    (BodyFittingError, "MESH_GENERATION_FAILED", "The body mesh could not be fitted"),
    (ReferenceObjectNotFoundError, "REFERENCE_OBJECT_NOT_FOUND", "The scale reference was not found in the photo"),
)


class JobDispatcher:
    def __init__(
        self,
        handlers: list[JobHandler],
        *,
        worker_version: str,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        self._handlers: dict[str, JobHandler] = {h.job_type: h for h in handlers}
        self._worker_version = worker_version
        self._clock = clock

    @property
    def job_types(self) -> tuple[str, ...]:
        return tuple(self._handlers)

    async def process(
        self,
        *,
        job_name: str,
        job_id: str,
        data: object,
        attempts_made: int,
        max_attempts: int,
    ) -> dict[str, Any]:
        """Return the envelope to store as the BullMQ return value, or raise to retry/fail."""
        started = self._clock()
        is_last_attempt = attempts_made + 1 >= max_attempts
        handler = self._handlers.get(job_name)
        if handler is None:
            # Never retry: nothing here can ever handle this job type.
            raise PermanentJobError(f"No handler for job type {job_name}")

        try:
            job = parse_job(job_name, data, expected_job_id=job_id)
        except ContractVersionMismatchError:
            return self._failure(job_id, job_name, None, "CONTRACT_VERSION_MISMATCH",
                                 "Unsupported contract version", False, started)
        except (ContractValidationError, UnknownJobTypeError) as error:
            # A malformed message cannot become valid on retry. The text names the field, never its value.
            raise PermanentJobError(f"Invalid {job_name} message: {error}") from None

        try:
            result = await handler.handle(job)
        except Exception as error:  # noqa: BLE001 - every failure must map to retry or a coded result
            failed = self._to_job_failure(error)
            if failed is None:
                # Unknown/transient. Log the type only: the message may carry user data.
                logger.error("job %s (%s) failed: %s", job_id, job_name, type(error).__name__)
                raise RetryableJobError(f"{type(error).__name__} while processing {job_name}") from None
            if failed.retryable and not is_last_attempt:
                raise RetryableJobError(f"{failed.code}: {failed.message}") from None
            return self._failure(job_id, job_name, job.entity_id, failed.code, failed.message,
                                 failed.retryable, started)

        return build_result(
            job,
            result=result,
            started_at=started,
            finished_at=self._clock(),
            worker_version=self._worker_version,
        )

    def _failure(self, job_id: str, job_type: str, entity_id: str | None, code: str, message: str,
                 retryable: bool, started: datetime) -> dict[str, Any]:
        return build_failure(
            job_id=job_id, job_type=job_type, entity_id=entity_id, code=code, message=message,
            retryable=retryable, started_at=started, finished_at=self._clock(),
            worker_version=self._worker_version,
        )

    @staticmethod
    def _to_job_failure(error: Exception) -> JobFailedError | None:
        if isinstance(error, JobFailedError):
            return error
        for exception_type, code, message in _CODE_BY_EXCEPTION:
            if isinstance(error, exception_type):
                return JobFailedError(code, message, retryable=False)
        return None
