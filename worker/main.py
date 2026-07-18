"""
worker/main.py

serendeva-ai — worker service FastAPI entry point.

Boots the application, wires up logging, and registers routers.
Run locally with:

    uvicorn worker.main:app --reload --port 8000
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI

from worker.config import settings
from shared.logger import setup_logger
from worker.routes import health

logger = setup_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    logger.info(
        "sérén-ai starting up",
        extra={"env": settings.APP_ENV, "port": settings.PORT},
    )
    yield
    # Shutdown
    logger.info("sérén-ai shutting down")


app = FastAPI(
    title=settings.APP_NAME,
    description="AI worker for Séréndeva — body measurement, avatar generation, outfit recommendation",
    version=settings.APP_VERSION,
    lifespan=lifespan,
)

app.include_router(health.router)