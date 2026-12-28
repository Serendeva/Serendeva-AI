"""`catalog:process` wiring: it shares the garment pipeline, and a worker without the models never builds it.

Offline and without the real models: the object store is replaced by a stub, and the weights folder is an
empty temporary one. That the handler is NOT yet registered is pinned by `test_every_real_job_type_is_registered`
in `test_garment_process_wiring.py`.
"""
from __future__ import annotations

from typing import Any

import pytest

from shared.exceptions import ConfigurationError
from worker.config import settings
from worker.dependencies import catalog_process, garment_process
from worker.jobs.garment_image import GarmentImagePipeline


@pytest.fixture(autouse=True)
def no_real_object_store(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(catalog_process, "get_object_store", lambda: object())
    monkeypatch.setattr(garment_process, "get_object_store", lambda: object())


def test_both_handlers_share_one_pipeline_so_the_models_load_once() -> None:
    pipeline = GarmentImagePipeline(object(), object(), object())  # type: ignore[arg-type]
    catalog = catalog_process.get_catalog_process_handler(pipeline)
    garment = garment_process.get_garment_process_handler(pipeline)
    assert catalog._pipeline is pipeline and garment._pipeline is pipeline  # noqa: SLF001


def test_a_worker_without_the_models_refuses_to_build_the_catalog_handler(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    monkeypatch.setattr(settings, "MODEL_WEIGHTS_DIR", str(tmp_path))
    with pytest.raises(ConfigurationError, match="MODEL_WEIGHTS_DIR"):
        catalog_process.get_catalog_process_handler()
