"""
worker/routes/health.py
 
Health check endpoints for the worker service.
 
Lets the NestJS API (and later, a load balancer) confirm the worker
process is alive and responding.
"""
from fastapi import APIRouter

from worker.config import settings
from shared.logger import setup_logger

logger = setup_logger(__name__)

router = APIRouter(
    prefix="/health",
    tags=["health"],)

@router.get("/")
async def health_check() -> dict:
    """
    Liveness probe.
 
    Returns 200 as long as the process is running. Does not check
    downstream dependencies (Redis, S3, Claude API, etc).
    """
    logger.info("Health check requested")
    return {"status": "ok", "app_name": settings.APP_NAME, "app_version": settings.APP_VERSION}

@router.get("/ready")
async def readiness() -> dict:
    """
    Readiness probe.
 
    Placeholder for now — will check Redis connectivity once the
    BullMQ consumer (worker/jobs/consumer.py) is wired up.
    """
    checks = {
        "redis": "not_configured",  # becomes "ok" / "down" once jobs/consumer.py exists
    }
 
    return {
        "status": "ok",
        "checks": checks,
    }
