"""Wires the `catalog:process` handler: the object store and the garment image pipeline.

NOT called from `worker/dependencies/queue.py` yet, on purpose: registering the handler makes the worker
consume the `catalog` queue, and the platform does not listen to that queue until BL-054 is done, so a
result would never be stored. When BL-054 has merged, register it in `get_job_handlers` and build the
pipeline ONCE so both handlers share the same loaded models (a second BiRefNet is about 1 GB of RAM):

    pipeline = get_garment_image_pipeline()
    ... get_garment_process_handler(pipeline), get_catalog_process_handler(pipeline) ...

Then add "catalog:process" to the expected set in `test_every_real_job_type_is_registered`
(`tests/worker/test_garment_process_wiring.py`), which is the test that keeps this queue unconsumed until then.
"""
from __future__ import annotations

from worker.dependencies.garment_process import get_garment_image_pipeline
from worker.dependencies.object_store import get_object_store
from worker.jobs.garment_image import GarmentImagePipeline
from worker.jobs.handlers.catalog_process import CatalogProcessHandler


def get_catalog_process_handler(pipeline: GarmentImagePipeline | None = None) -> CatalogProcessHandler:
    return CatalogProcessHandler(get_object_store(), pipeline or get_garment_image_pipeline())
