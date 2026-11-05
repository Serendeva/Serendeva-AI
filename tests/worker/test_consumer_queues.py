from worker.jobs.consumer import QueueConsumer
from worker.jobs.dispatcher import JobDispatcher


class H:
    def __init__(self, job_type: str) -> None:
        self.job_type = job_type


def consumer(*job_types: str) -> QueueConsumer:
    return QueueConsumer(redis_url="redis://x", prefix="",
                         dispatcher=JobDispatcher([H(t) for t in job_types], worker_version="v"))


def test_only_queues_with_a_handler_are_consumed() -> None:
    assert consumer("outfit:recommend").queues == ("outfit",)
    assert consumer("garment:process", "garment:generate-3d", "body:measure").queues == ("body", "garment")


def test_nothing_runs_before_start() -> None:
    assert consumer("outfit:recommend").is_running is False
