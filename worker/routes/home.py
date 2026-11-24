"""
worker/routes/home.py

The welcome page at ``GET /``: a quick, human check that the worker is up and what it is doing.

It shows only harmless facts (name, version, environment, whether the job listener is running and
on which queues, uptime): never settings values, credentials, job data or user data. The page is
self-contained and loads nothing from other sites. Machines should keep using ``/health/`` and
``/health/ready``; this page is for people. In production the worker publishes no port, so only
someone already on the host can open it.
"""
import html
import time
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from worker.config import settings

router = APIRouter(tags=["home"])

PAGE = (Path(__file__).resolve().parent.parent / "static" / "index.html").read_text(encoding="utf-8")
_STARTED = time.monotonic()


def _listener(request: Request) -> tuple[str, str]:
    """(css state, text) for the job listener, from the consumer main.py stored on app.state."""
    consumer = getattr(request.app.state, "consumer", None)
    if consumer is None:
        return "off", "off"
    if consumer.is_running:
        queues = ", ".join(consumer.queues) or "no queues"
        return "on", f"on ({queues})"
    return "down", "down"


def _uptime(seconds: float) -> str:
    minutes, _ = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    days, hours = divmod(hours, 24)
    if days:
        return f"{days}d {hours}h"
    if hours:
        return f"{hours}h {minutes}m"
    return f"{minutes}m" if minutes else "less than a minute"


@router.get("/", response_class=HTMLResponse, include_in_schema=False)
async def welcome(request: Request) -> HTMLResponse:
    state, listener = _listener(request)
    values = {
        "app_name": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "environment": settings.APP_ENV,
        "listener_state": state,
        "listener": listener,
        "uptime": _uptime(time.monotonic() - _STARTED),
    }
    page = PAGE
    for name, value in values.items():
        page = page.replace("{{" + name + "}}", html.escape(str(value)))
    # The status changes from one request to the next: never serve a cached copy.
    return HTMLResponse(page, headers={"Cache-Control": "no-store"})
