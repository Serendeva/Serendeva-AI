"""`catalog:process` — turn a vendor's catalog photo into a cut-out, a thumbnail and a classification.

The same pipeline as `garment:process` (`worker/jobs/garment_image.py`), so a catalog item and a wardrobe
garment are described by the same models. Only the folder differs: the platform accepts result keys inside
``vendors/{vendorId}/catalog/{catalogItemId}/`` (HANDLER_GUIDE.md §5.6).

Decisions that are easy to get wrong:
  * ``vendorHints`` are evidence only. They are not sent to a model and not copied into the result: the
    platform keeps the values the vendor typed, and stores the worker's own answer next to them.
  * ``options.generate3d`` is not honoured: no mesh generator exists (``garment:generate-3d`` is deferred),
    so ``asset3d`` stays null and nothing is written for it. The platform treats null as "no 3D asset".
  * Not registered in ``worker/dependencies/queue.py``. Registering makes the worker consume the `catalog`
    queue, and until the platform listens to it (BL-054) a result would never be stored.

All computation happens BEFORE the first write, so a failed job leaves no half-finished output. Output
keys are fixed names, so a re-run overwrites with the same result (at-least-once delivery). Failure
messages are fixed text: keys and ids never appear in them.
"""
from __future__ import annotations

import posixpath
import re

from pydantic import BaseModel

from shared.contracts import ParsedJob
from shared.contracts.generated import CatalogProcessResult
from shared.exceptions import JobFailedError
from shared.logger import setup_logger
from worker.jobs.garment_image import GarmentImagePipeline
from worker.ports.outbound.object_store import ObjectStorePort

logger = setup_logger(__name__)

JOB_TYPE = "catalog:process"
_CATALOG_FOLDER = re.compile(r"vendors/(?P<vendor>[^/]+)/catalog/(?P<item>[^/]+)")


class CatalogProcessHandler:
    job_type = JOB_TYPE

    def __init__(self, store: ObjectStorePort, pipeline: GarmentImagePipeline) -> None:
        self._store = store
        self._pipeline = pipeline

    async def handle(self, job: ParsedJob) -> BaseModel:
        data = job.data
        folder = self._output_folder(data.original_image_key, data.vendor_id, data.catalog_item_id)

        original = await self._store.get_bytes(data.original_image_key)  # ImageDownloadError if missing
        processed = await self._pipeline.process(original)

        processed_key, thumbnail_key = f"{folder}/processed.png", f"{folder}/thumb.webp"
        await self._store.put_bytes(processed_key, processed.cutout_png, "image/png")
        await self._store.put_bytes(thumbnail_key, processed.thumbnail_webp, "image/webp")

        logger.info("catalog:process done (confidence=%.2f)", processed.classification.confidence)
        return CatalogProcessResult.model_validate(
            {
                "processedImageKey": processed_key,
                "thumbnailKey": thumbnail_key,
                "classification": processed.classification.model_dump(mode="json", by_alias=True),
                "detectedMeasurements": None,  # no measurement method exists yet
                "asset3d": None,  # no mesh generator exists (garment:generate-3d is deferred)
                "extra": {},
            }
        )

    @staticmethod
    def _output_folder(original_key: str, vendor_id: str, catalog_item_id: str) -> str:
        """The catalog item's folder, taken from the payload key and checked against both ids."""
        folder = posixpath.dirname(original_key)
        match = _CATALOG_FOLDER.fullmatch(folder)
        if (
            match is None
            or match["vendor"] != vendor_id
            or match["item"] != catalog_item_id
            or ".." in folder.split("/")
        ):
            raise JobFailedError(
                "INPUT_ASSET_MISSING", "The original image is not in the catalog item's folder", retryable=False
            )
        return folder
