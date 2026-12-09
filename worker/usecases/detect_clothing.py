"""worker/usecases/detect_clothing.py — satisfies DetectClothingPort structurally."""
from shared.exceptions import ClassificationFailedError
from shared.logger import setup_logger
from worker.ports.outbound.clothing_classifier import ClothingClassifierPort
from worker.schemas.clothing import ClothingDetectRequest, ClothingDetectResponse

logger = setup_logger(__name__)


class DetectClothingUseCase:
    def __init__(self, classifier: ClothingClassifierPort):
        self.classifier = classifier

    async def execute(self, request: ClothingDetectRequest) -> ClothingDetectResponse:
        try:
            image_bytes = b""  # TODO: fetch from request.image_url via R2/S3 adapter
            result = await self.classifier.classify(image_bytes)
        except Exception as e:
            logger.error(f"Classification failed: {e}")
            raise ClassificationFailedError("Could not classify garment image") from e
        return ClothingDetectResponse(**result)
