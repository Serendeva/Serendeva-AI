"""Port for one job type's business logic. The dispatcher knows nothing about what a handler does."""

from typing import Protocol

from pydantic import BaseModel

from shared.contracts import ParsedJob


class JobHandler(Protocol):
    job_type: str

    async def handle(self, job: ParsedJob) -> BaseModel | dict[str, object]:
        """Return the job type's result (see CONTRACTS_AND_EVENTS.md §3).

        Raise `shared.exceptions.JobFailedError` for a failure the platform should see with a contract
        error code. Any other exception is treated as a transient failure and retried.
        """
        ...
