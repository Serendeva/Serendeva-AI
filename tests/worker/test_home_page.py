"""The welcome page at GET /: up, honest about the job listener, and leaks nothing."""
from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from worker.config import settings
from worker.main import app
from worker.routes import home


class FakeConsumer:
    def __init__(self, *, running: bool, queues: tuple[str, ...] = ("outfit",)) -> None:
        self.is_running = running
        self.queues = queues


@pytest.fixture
def client():  # noqa: ANN201
    # No `with`: the lifespan (and so the real BullMQ consumer) is not started.
    yield TestClient(app)
    app.state.consumer = None


def test_the_welcome_page_says_the_worker_is_running(client) -> None:  # noqa: ANN001
    app.state.consumer = None
    response = client.get("/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert response.headers["cache-control"] == "no-store"
    body = response.text
    assert "Welcome to Sérén.ai" in body
    assert f"{settings.APP_NAME} is running" in body
    assert settings.APP_VERSION in body and settings.APP_ENV in body
    assert '<b class="listener-off">off</b>' in body
    assert "{{" not in body  # every placeholder was filled


def test_the_page_names_the_queues_while_the_listener_runs(client) -> None:  # noqa: ANN001
    app.state.consumer = FakeConsumer(running=True, queues=("garment", "outfit"))
    assert '<b class="listener-on">on (garment, outfit)</b>' in client.get("/").text


def test_the_page_says_down_when_the_listener_has_stopped(client) -> None:  # noqa: ANN001
    app.state.consumer = FakeConsumer(running=False)
    assert '<b class="listener-down">down</b>' in client.get("/").text


def test_the_page_shows_no_secrets_and_loads_nothing_from_other_sites(client, monkeypatch) -> None:  # noqa: ANN001
    monkeypatch.setattr(settings, "R2_SECRET_ACCESS_KEY", "r2-secret-do-not-show")
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "sk-ant-do-not-show")
    monkeypatch.setattr(settings, "INTERNAL_SERVICE_SECRET", "hmac-do-not-show")
    monkeypatch.setattr(settings, "REDIS_URL", "redis://:redis-password@redis-host:6379/0")
    body = client.get("/").text
    for secret in ("r2-secret", "sk-ant", "hmac-do-not", "redis-password", "redis-host"):
        assert secret not in body
    assert not re.search(r"https?://", body)


def test_values_are_escaped_before_they_reach_the_page(client, monkeypatch) -> None:  # noqa: ANN001
    monkeypatch.setattr(settings, "APP_ENV", "<script>alert(1)</script>")
    body = client.get("/").text
    assert "<script>alert(1)</script>" not in body
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in body


@pytest.mark.parametrize(
    ("seconds", "text"),
    [(5, "less than a minute"), (125, "2m"), (3 * 3600 + 7 * 60, "3h 7m"), (2 * 86400 + 5 * 3600, "2d 5h")],
)
def test_uptime_reads_like_a_person_would_say_it(seconds: float, text: str) -> None:
    assert home._uptime(seconds) == text


def test_the_page_is_not_in_the_api_schema() -> None:
    assert all(route.path != "/" or not route.include_in_schema for route in app.routes if hasattr(route, "path"))
