"""fim/main.py — only needed if fim runs as its own standalone server
(separate container). If worker+fim share a container, worker/main.py
mounts fim's routers directly instead of this file being used."""
from fastapi import FastAPI

from fim.config import settings
from fim.routes import health, outfit

app = FastAPI(title=settings.APP_NAME, version=settings.APP_VERSION)

app.include_router(health.router)
app.include_router(outfit.router)
