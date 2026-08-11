"""
worker/main.py

serendeva-ai — worker service FastAPI entry point.
Run locally with:

    uvicorn worker.main:app --reload --port 8000
"""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from worker.config import settings
from shared.logger import setup_logger
from worker.routes import health, clothing, garment_mesh, body_scan, size_estimate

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

STATIC_DIR = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

app.include_router(health.router)

app.include_router(clothing.router)
app.include_router(garment_mesh.router)
app.include_router(body_scan.router)
app.include_router(size_estimate.router)


@app.get("/", response_class=FileResponse)
async def root():
    return FileResponse(str(STATIC_DIR / "index.html"))
