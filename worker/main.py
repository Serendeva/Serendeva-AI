"""
worker/main.py

serendeva-ai — worker service FastAPI entry point.

The worker is NOT a client-facing API. Every request from the apps goes to the
core backend (serendeva-platform), which enqueues BullMQ jobs; this service
consumes them and writes results back over the queue (SYSTEM_ARCHITECTURE.md
§2.2). The only HTTP surface here is the health probes Droplet B's healthcheck
uses (OPERATIONS_AND_RELIABILITY.md §2) and a read-only welcome page at `/` that
shows people the worker is up (routes/home.py). The direct use-case routes are a
local-development aid and stay off unless DEBUG_ROUTES_ENABLED=true.

Run locally with:

    uvicorn worker.main:app --reload --port 8000
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from shared.logger import setup_logger
from worker.config import settings
from worker.dependencies.queue import get_queue_consumer
from worker.routes import health, home

logger = setup_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    logger.info("sérén-ai starting up", extra={"env": settings.APP_ENV, "port": settings.PORT})
    app.state.consumer = None
    if settings.QUEUE_CONSUMER_ENABLED:
        app.state.consumer = get_queue_consumer()
        await app.state.consumer.start()
    yield
    logger.info("sérén-ai shutting down")
    if app.state.consumer is not None:
        # Lets in-flight jobs finish; BullMQ re-delivers any that are cut off (handlers are idempotent).
        await app.state.consumer.stop()


app = FastAPI(
    title=settings.APP_NAME,
    description="AI worker for Séréndeva: BullMQ consumer for the core backend's jobs",
    version=settings.APP_VERSION,
    lifespan=lifespan,
    # No interactive docs on a service that has no public API.
    docs_url="/docs" if settings.DEBUG_ROUTES_ENABLED else None,
    redoc_url=None,
    openapi_url="/openapi.json" if settings.DEBUG_ROUTES_ENABLED else None,
)

app.include_router(home.router)
app.include_router(health.router)

if settings.DEBUG_ROUTES_ENABLED:
    # Imported here so a production process never even loads the debug routers.
    from worker.routes import body_scan, clothing, garment_mesh, size_estimate

    logger.warning("DEBUG_ROUTES_ENABLED: direct use-case routes are mounted (development only)")
    app.include_router(clothing.router)
    app.include_router(garment_mesh.router)
    app.include_router(body_scan.router)
    app.include_router(size_estimate.router)
