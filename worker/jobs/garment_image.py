"""The garment image pipeline shared by `garment:process` and `catalog:process`.

One photo in, one cut-out, one thumbnail and one classification out. It reads and writes nothing: the
handler that owns the job decides where the bytes come from and which folder they go to. Keeping the
pipeline here is what lets a vendor's catalog photo and a user's wardrobe photo go through the very same
models, and lets the worker load each model once (a second copy of BiRefNet is about 1 GB of RAM).

Order (HANDLER_GUIDE.md §5.1): remove background -> classify the cut-out -> colours and thumbnail from
pixels. The classifier sees only the cut-out: no ids, no keys, no background.
"""
from __future__ import annotations

from dataclasses import dataclass

from pydantic import ValidationError

from shared.contracts.generated import Classification
from shared.exceptions import BackgroundRemovalError, ClassificationFailedError
from worker.ports.outbound.background_remover import BackgroundRemoverPort
from worker.ports.outbound.garment_classifier import GarmentClassification, GarmentClassifierPort
from worker.ports.outbound.garment_imaging import GarmentImagingPort


@dataclass(frozen=True)
class ProcessedGarmentImage:
    cutout_png: bytes
    thumbnail_webp: bytes
    classification: Classification


class GarmentImagePipeline:
    def __init__(
        self,
        remover: BackgroundRemoverPort,
        classifier: GarmentClassifierPort,
        imaging: GarmentImagingPort,
    ) -> None:
        self._remover = remover
        self._classifier = classifier
        self._imaging = imaging

    async def process(self, original: bytes) -> ProcessedGarmentImage:
        """Run the three steps. Nothing is written anywhere, so a failure leaves nothing behind."""
        cutout = await self._remover.remove_background(original)
        found = await self._classifier.classify(cutout)
        colours = await self._imaging.dominant_colors(cutout)
        if not colours:
            raise BackgroundRemovalError("The cut-out has no visible pixels")
        thumbnail = await self._imaging.thumbnail_webp(cutout)
        return ProcessedGarmentImage(cutout, thumbnail, self._classification(found, colours))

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
