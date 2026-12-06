"""BullMQ consumer: one `Worker` per queue that has at least one registered handler.

Inbound adapter at the same layer as `routes/`. It only translates between BullMQ and the dispatcher:
`job.name` selects the handler, `job.data` is the whole contract envelope, `job.id` is the
authoritative job id. Queue names, key prefix and Redis come from the platform's contract/config, so
the API's `QueueEvents` sees this worker's results (CONTRACTS_AND_EVENTS.md §2, §4).
"""

from __future__ import annotations

from typing import Any

from bullmq import Worker
from bullmq.custom_errors import UnrecoverableError

from shared.contracts import JOB_SPECS, QUEUE_CONCURRENCY
from shared.logger import setup_logger
from worker.jobs.dispatcher import JobDispatcher
from worker.jobs.errors import PermanentJobError

logger = setup_logger(__name__)

# Platform default (DEFAULT_JOB_OPTIONS.attempts) when a job carries no explicit option.
DEFAULT_ATTEMPTS = 3


class QueueConsumer:
    def __init__(self, *, redis_url: str, prefix: str, dispatcher: JobDispatcher) -> None:
        self._redis_url = redis_url
        self._prefix = prefix
        self._dispatcher = dispatcher
        self._workers: list[Worker] = []

    @property
    def queues(self) -> tuple[str, ...]:
        """Only queues with a registered handler are consumed; others keep their jobs for a worker that can."""
        names = {JOB_SPECS[job_type].queue for job_type in self._dispatcher.job_types}
        return tuple(sorted(names))

    @property
    def is_running(self) -> bool:
        return bool(self._workers) and all(w.running and not w.closing for w in self._workers)

    async def start(self) -> None:
        for queue in self.queues:
            options: dict[str, Any] = {
                "connection": self._redis_url,
                "concurrency": QUEUE_CONCURRENCY[queue],
            }
            if self._prefix:
                options["prefix"] = self._prefix
            self._workers.append(Worker(queue, self._process, options))
            logger.info("consuming queue %s (concurrency %s)", queue, options["concurrency"])

    async def stop(self) -> None:
        for worker in self._workers:
            await worker.close()
        self._workers.clear()

    async def _process(self, job: Any, token: str) -> dict[str, Any]:
        attempts = job.opts.get("attempts", DEFAULT_ATTEMPTS)
        try:
            return await self._dispatcher.process(
                job_name=job.name,
                job_id=str(job.id),
                data=job.data,
                attempts_made=job.attemptsMade,
                max_attempts=attempts,
            )
        except PermanentJobError as error:
            raise UnrecoverableError(str(error)) from None
