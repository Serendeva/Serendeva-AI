"""`garment:process` wiring: what is registered, and that a worker without its models never starts.

Offline and without the real models: the object store is replaced by a stub, and the weights folder is an
empty temporary one. The real round trip (an upload to a READY garment) is run on the rig, not here.
"""
from __future__ import annotations

from typing import Any

import pytest

from shared.exceptions import ConfigurationError
from worker.config import Settings, settings
from worker.dependencies import garment_process, queue


@pytest.fixture(autouse=True)
def no_real_object_store(monkeypatch: pytest.MonkeyPatch) -> None:
    # Building the real store needs R2 settings; these tests are about the models, not the bucket.
    monkeypatch.setattr(garment_process, "get_object_store", lambda: object())


def test_a_worker_without_the_models_refuses_to_start(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    monkeypatch.setattr(settings, "MODEL_WEIGHTS_DIR", str(tmp_path))
    with pytest.raises(ConfigurationError, match="MODEL_WEIGHTS_DIR"):
        garment_process.get_garment_process_handler()


def test_the_error_names_the_model_and_the_fix_but_no_path(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    monkeypatch.setattr(settings, "MODEL_WEIGHTS_DIR", str(tmp_path))
    with pytest.raises(ConfigurationError) as raised:
        garment_process.get_garment_process_handler()
    message = str(raised.value)
    assert "birefnet-512@" in message  # the default remover (decision 0003) is the first model it checks
    assert "fetch_model_weights.py" in message
    assert str(tmp_path) not in message


def test_birefnet_is_the_default_background_remover(monkeypatch: pytest.MonkeyPatch) -> None:
    loaded: list[str] = []
    monkeypatch.setattr(garment_process.BiRefNetBackgroundRemover, "load", lambda folder: loaded.append("birefnet"))
    monkeypatch.setattr(garment_process.U2NetpBackgroundRemover, "load", lambda folder: loaded.append("u2netp"))
    default = Settings.model_fields["BACKGROUND_REMOVER_ADAPTER"].default  # not a local .env's value
    assert default == "birefnet"
    monkeypatch.setattr(settings, "BACKGROUND_REMOVER_ADAPTER", default)
    garment_process.get_background_remover()
    assert loaded == ["birefnet"]


def test_u2netp_is_used_when_chosen(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    monkeypatch.setattr(settings, "BACKGROUND_REMOVER_ADAPTER", "u2netp")
    monkeypatch.setattr(settings, "MODEL_WEIGHTS_DIR", str(tmp_path))
    with pytest.raises(ConfigurationError, match="u2netp@"):  # it checks U²-Netp's file, not BiRefNet's
        garment_process.get_background_remover()


def test_an_unknown_background_remover_stops_the_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "BACKGROUND_REMOVER_ADAPTER", "rembg")
    with pytest.raises(ConfigurationError, match="BACKGROUND_REMOVER_ADAPTER"):
        garment_process.get_background_remover()


def test_only_the_fashionclip_classifier_exists(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "CLASSIFIER_ADAPTER", "claude")
    with pytest.raises(ConfigurationError, match="CLASSIFIER_ADAPTER"):
        garment_process.get_garment_classifier()


def test_every_real_job_type_is_registered(monkeypatch: pytest.MonkeyPatch) -> None:
    class StubGarmentHandler:
        job_type = "garment:process"

    class StubAvatarHandler:
        job_type = "avatar:generate"

    monkeypatch.setattr(queue, "get_garment_process_handler", lambda: StubGarmentHandler())
    monkeypatch.setattr(queue, "get_avatar_generate_handler", lambda: StubAvatarHandler())
    assert {handler.job_type for handler in queue.get_job_handlers()} == {
        "outfit:recommend",
        "garment:process",
        "avatar:generate",
    }
