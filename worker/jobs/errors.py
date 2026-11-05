"""Outcomes of one job attempt that tell the BullMQ consumer to retry or to stop."""


class RetryableJobError(Exception):
    """Raise out of the processor so BullMQ retries the attempt (3 attempts, exponential backoff)."""


class PermanentJobError(Exception):
    """Raise out of the processor so BullMQ fails the job at once, with no retries (UnrecoverableError)."""
