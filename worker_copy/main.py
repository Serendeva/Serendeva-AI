"""
worker/main.py

serendeva-ai — worker service FastAPI entry point.
Run locally with:

    uvicorn worker.main:app --reload --port 8000
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI

from worker.config import settings
from shared.logger import setup_logger
from worker.routes import health, qr, clothing, garment_mesh, body_scan, size_estimate

logger = setup_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("sérén-ai starting up", extra={"env": settings.APP_ENV, "port": settings.PORT})
    yield
    logger.info("sérén-ai shutting down")


app = FastAPI(
    title=settings.APP_NAME,
    description="AI worker for Séréndeva — clothing detection, garment mesh, body scan, size estimation, QR parsing",
    version=settings.APP_VERSION,
    lifespan=lifespan,
)

app.include_router(health.router)
app.include_router(qr.router)
app.include_router(clothing.router)
app.include_router(garment_mesh.router)
app.include_router(body_scan.router)
app.include_router(size_estimate.router)
