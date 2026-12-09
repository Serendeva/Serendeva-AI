"""`garment:process` — turn an uploaded photo into a cut-out, a thumbnail and a classification.

Flow (HANDLER_GUIDE.md §5.1): read original -> remove background -> classify the cut-out -> colours and
thumbnail from pixels -> write ``processed.png`` then ``thumb.webp`` -> return keys + classification.

All computation happens BEFORE the first write, so a failed job leaves no half-finished output in R2.
Output keys are fixed names inside the garment's own folder, so a re-run overwrites with the same
result (at-least-once delivery). Failure messages are fixed text: keys and ids never appear in them.
"""
from __future__ import annotations

import posixpath
import re

from pydantic import BaseModel, ValidationError

from shared.contracts import ParsedJob
from shared.contracts.generated import Classification, GarmentProcessResult
from shared.exceptions import BackgroundRemovalError, ClassificationFailedError, JobFailedError
from shared.logger import setup_logger
from worker.ports.outbound.background_remover import BackgroundRemoverPort
from worker.ports.outbound.garment_classifier import GarmentClassification, GarmentClassifierPort
from worker.ports.outbound.garment_imaging import GarmentImagingPort
from worker.ports.outbound.object_store import ObjectStorePort

logger = setup_logger(__name__)

JOB_TYPE = "garment:process"
# The platform only accepts result keys inside users/{userId}/garments/{garmentId}/ (CONTRACTS §6).
_GARMENT_FOLDER = re.compile(r"users/(?P<user>[^/]+)/garments/(?P<garment>[^/]+)")


class GarmentProcessHandler:
    job_type = JOB_TYPE

    def __init__(
        self,
        store: ObjectStorePort,
        remover: BackgroundRemoverPort,
        classifier: GarmentClassifierPort,
        imaging: GarmentImagingPort,
    ) -> None:
        self._store = store
        self._remover = remover
        self._classifier = classifier
        self._imaging = imaging

    async def handle(self, job: ParsedJob) -> BaseModel:
        data = job.data
        folder = self._output_folder(data.original_image_key, data.garment_id)

        original = await self._store.get_bytes(data.original_image_key)  # ImageDownloadError if missing
        cutout = await self._remover.remove_background(original)
        # The model sees only the cut-out: no ids, no keys, no background.
        found = await self._classifier.classify(cutout)
        colours = await self._imaging.dominant_colors(cutout)
        if not colours:
            raise BackgroundRemovalError("The cut-out has no visible pixels")
        thumbnail = await self._imaging.thumbnail_webp(cutout)
        classification = self._classification(found, colours)

        processed_key, thumbnail_key = f"{folder}/processed.png", f"{folder}/thumb.webp"
        await self._store.put_bytes(processed_key, cutout, "image/png")
        await self._store.put_bytes(thumbnail_key, thumbnail, "image/webp")

        logger.info("garment:process done (confidence=%.2f)", classification.confidence)
        return GarmentProcessResult.model_validate(
            {
                "processedImageKey": processed_key,
                "thumbnailKey": thumbnail_key,
                "classification": classification.model_dump(mode="json", by_alias=True),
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

    @staticmethod
    def _classification(found: GarmentClassification, colours: tuple[str, ...]) -> Classification:
        try:
            return Classification.model_validate(
                {
                    "category": found.category,
                    "style": found.style,
                    "primaryColor": colours[0],
                    "secondaryColor": colours[1] if len(colours) > 1 else None,
                    "colorPalette": list(colours),
                    "fabric": found.fabric,
                    "tags": list(found.tags),
                    "confidence": found.confidence,
                }
            )
        except ValidationError:
            # A category/style outside the contract enum can never become valid on retry.
            raise ClassificationFailedError("The classifier returned a value outside the contract") from None
