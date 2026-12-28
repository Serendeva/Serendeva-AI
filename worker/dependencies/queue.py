"""Wires handlers into the dispatcher and the BullMQ consumer.

Only job types with a real handler are registered, and only their queues are consumed. The platform
keeps queueing the others, so they wait for a worker that can process them instead of receiving mock
output (a fake classification would be written into a real wardrobe).
`garment:process` is registered with its real adapters: the R2 object store, BiRefNet (decision 0003; U2-Netp, baked
into the image, with BACKGROUND_REMOVER_ADAPTER=u2netp) and FashionCLIP (weights in MODEL_WEIGHTS_DIR,
`scripts/fetch_model_weights.py`). Without the weights the worker
stops here, with a ConfigurationError, before it takes any job.
`avatar:generate` is registered with the procedural mannequin, its thumbnail renderer and MediaPipe's pose landmarker
(pinned model file in MODEL_WEIGHTS_DIR, mediapipe installed by ``INSTALL_AI=true``). It shares the `avatar` queue with
`avatar:render-try-on`, which has no handler: a try-on job that reaches this worker fails at once with "No handler"
instead of waiting. That is the product's state (try-on is deferred and the platform has an off switch for it, N6).

`catalog:process` is built (`worker/jobs/handlers/catalog_process.py`, wired in `dependencies/catalog_process.py`)
but NOT registered: that would make the worker consume the `catalog` queue, and the platform does not listen to it
until BL-054.

Pending handlers: garment:generate-3d, body:measure, avatar:render-try-on (each needs a real adapter).
"""
from worker.adapters.fim_client.in_process_fim import InProcessFimRecommender
from worker.config import settings
from worker.dependencies.avatar_generate import get_avatar_generate_handler
from worker.dependencies.garment_process import get_garment_process_handler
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
    # The recommender reports its scorer's version to the platform for explainability (SRS NFR-28).
    return [
        OutfitRecommendHandler(get_outfit_recommender()),
        get_garment_process_handler(),
        get_avatar_generate_handler(),
    ]


def get_queue_consumer() -> QueueConsumer:
    dispatcher = JobDispatcher(get_job_handlers(), worker_version=f"serendeva-ai@{settings.APP_VERSION}")
    return QueueConsumer(redis_url=settings.REDIS_URL, prefix=settings.QUEUE_PREFIX, dispatcher=dispatcher)
