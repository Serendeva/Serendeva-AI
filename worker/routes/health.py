"""
worker/routes/health.py
 
Health check endpoints for the worker service.
 
Lets the NestJS API (and later, a load balancer) confirm the worker
process is alive and responding.
"""
from fastapi import APIRouter, HTTPException, Request

from shared.logger import setup_logger
from worker.config import settings

logger = setup_logger(__name__)

router = APIRouter(
    prefix="/health",
    tags=["health"],)

@router.get("/")
async def health_check() -> dict[str, str]:
    """
    Liveness probe.
 
    Returns 200 as long as the process is running. Does not check
    downstream dependencies (Redis, S3, Claude API, etc).
    """
    logger.info("Health check requested")
    return {"status": "ok", "app_name": settings.APP_NAME, "app_version": settings.APP_VERSION}

@router.get("/ready")
async def readiness(request: Request) -> dict[str, object]:
    """
    Readiness probe: 200 only while the queue consumer is running.

    A worker that cannot reach Redis is not ready, whatever its HTTP server says.
    """
    consumer = getattr(request.app.state, "consumer", None)
    if consumer is None:
        checks = {"queue_consumer": "disabled"}
    elif consumer.is_running:
        checks = {"queue_consumer": "ok", "queues": ",".join(consumer.queues)}
    else:
        raise HTTPException(status_code=503, detail={"queue_consumer": "down"})
    return {"status": "ok", "checks": checks}
