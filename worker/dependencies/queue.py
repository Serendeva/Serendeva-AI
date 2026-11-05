"""Wires handlers into the dispatcher and the BullMQ consumer.

Only job types with a real handler are registered, and only their queues are consumed. The platform
keeps queueing the others, so they wait for a worker that can process them instead of receiving mock
output (a fake classification would be written into a real wardrobe).
Pending handlers: garment:process, garment:generate-3d, body:measure, avatar:generate,
avatar:render-try-on, catalog:process (each needs a real adapter and the R2 object store).
"""
from worker.adapters.fim_client.in_process_fim import InProcessFimRecommender
from worker.config import settings
from worker.jobs.consumer import QueueConsumer
from worker.jobs.dispatcher import JobDispatcher
from worker.jobs.handler import JobHandler
from worker.jobs.handlers.outfit_recommend import OutfitRecommendHandler
from worker.ports.outbound.outfit_recommender import OutfitRecommenderPort


def get_outfit_recommender() -> OutfitRecommenderPort:
    if settings.FIM_ADAPTER != "in_process":
        raise NotImplementedError("FIM_ADAPTER=http has no adapter yet; use in_process")
    return InProcessFimRecommender()


def get_job_handlers() -> list[JobHandler]:
    # Model version is reported to the platform for explainability (SRS NFR-28). The scorer is still the mock.
    return [OutfitRecommendHandler(get_outfit_recommender(), model_version="fim-mock-0.1.0")]


def get_queue_consumer() -> QueueConsumer:
    dispatcher = JobDispatcher(get_job_handlers(), worker_version=f"serendeva-ai@{settings.APP_VERSION}")
    return QueueConsumer(redis_url=settings.REDIS_URL, prefix=settings.QUEUE_PREFIX, dispatcher=dispatcher)
