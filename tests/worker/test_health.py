from fastapi import FastAPI
from fastapi.testclient import TestClient

from worker.config import settings
from worker.routes.health import router


class FakeConsumer:
    def __init__(self, *, is_running: bool, queues: tuple[str, ...] = ()) -> None:
        self.is_running = is_running
        self.queues = queues


def create_client() -> tuple[FastAPI, TestClient]:
    app = FastAPI()
    app.include_router(router)
    return app, TestClient(app)


def test_liveness_returns_ok_with_application_settings() -> None:
    _, client = create_client()

    response = client.get("/health/")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "app_name": settings.APP_NAME,
        "app_version": settings.APP_VERSION,
    }


def test_readiness_with_no_consumer_reports_disabled() -> None:
    app, client = create_client()
    app.state.consumer = None

    response = client.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "checks": {"queue_consumer": "disabled"},
    }


def test_readiness_with_running_consumer_reports_queues() -> None:
    app, client = create_client()
    app.state.consumer = FakeConsumer(is_running=True, queues=("body", "outfit"))

    response = client.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "checks": {"queue_consumer": "ok", "queues": "body,outfit"},
    }


def test_readiness_with_stopped_consumer_reports_down() -> None:
    app, client = create_client()
    app.state.consumer = FakeConsumer(is_running=False)

    response = client.get("/health/ready")

    assert response.status_code == 503
    assert response.json() == {"detail": {"queue_consumer": "down"}}
