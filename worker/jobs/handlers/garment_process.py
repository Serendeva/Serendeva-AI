"""`garment:process` — turn an uploaded photo into a cut-out, a thumbnail and a classification.

Flow (HANDLER_GUIDE.md §5.1): read original -> the shared image pipeline (remove background, classify the
cut-out, colours and thumbnail from pixels, see `worker/jobs/garment_image.py`) -> write ``processed.png``
then ``thumb.webp`` -> return keys + classification.

All computation happens BEFORE the first write, so a failed job leaves no half-finished output in R2.
Output keys are fixed names inside the garment's own folder, so a re-run overwrites with the same
result (at-least-once delivery). Failure messages are fixed text: keys and ids never appear in them.
"""
from __future__ import annotations

import posixpath
import re

from pydantic import BaseModel

from shared.contracts import ParsedJob
from shared.contracts.generated import GarmentProcessResult
from shared.exceptions import JobFailedError
from shared.logger import setup_logger
from worker.jobs.garment_image import GarmentImagePipeline
from worker.ports.outbound.object_store import ObjectStorePort

logger = setup_logger(__name__)

JOB_TYPE = "garment:process"
# The platform only accepts result keys inside users/{userId}/garments/{garmentId}/ (CONTRACTS §6).
_GARMENT_FOLDER = re.compile(r"users/(?P<user>[^/]+)/garments/(?P<garment>[^/]+)")


class GarmentProcessHandler:
    job_type = JOB_TYPE

    def __init__(self, store: ObjectStorePort, pipeline: GarmentImagePipeline) -> None:
        self._store = store
        self._pipeline = pipeline

    async def handle(self, job: ParsedJob) -> BaseModel:
        data = job.data
        folder = self._output_folder(data.original_image_key, data.garment_id)

        original = await self._store.get_bytes(data.original_image_key)  # ImageDownloadError if missing
        processed = await self._pipeline.process(original)

        processed_key, thumbnail_key = f"{folder}/processed.png", f"{folder}/thumb.webp"
        await self._store.put_bytes(processed_key, processed.cutout_png, "image/png")
        await self._store.put_bytes(thumbnail_key, processed.thumbnail_webp, "image/webp")

        logger.info("garment:process done (confidence=%.2f)", processed.classification.confidence)
        return GarmentProcessResult.model_validate(
            {
                "processedImageKey": processed_key,
                "thumbnailKey": thumbnail_key,
                "classification": processed.classification.model_dump(mode="json", by_alias=True),
                "detectedMeasurements": None,  # no measurement method exists yet
            }
        )

    @staticmethod
    def _output_folder(original_key: str, garment_id: str) -> str:
        """The garment's folder, taken from the payload key and checked against the garment id."""
        folder = posixpath.dirname(original_key)
        match = _GARMENT_FOLDER.fullmatch(folder)
        if match is None or match["garment"] != garment_id or ".." in folder.split("/"):
            raise JobFailedError(
                "INPUT_ASSET_MISSING", "The original image is not in the garment's folder", retryable=False
            )
        return folder
