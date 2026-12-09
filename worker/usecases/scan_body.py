"""worker/usecases/scan_body.py — two-step pipeline: landmarks then body fit."""
from shared.exceptions import BodyFittingError, LandmarkDetectionError
from shared.logger import setup_logger
from worker.ports.outbound.body_fitter import BodyFitterPort
from worker.ports.outbound.body_landmark_detector import BodyLandmarkDetectorPort
from worker.schemas.body_scan import BodyScanRequest, BodyScanResponse

logger = setup_logger(__name__)


class ScanBodyUseCase:
    def __init__(self, landmark_detector: BodyLandmarkDetectorPort, body_fitter: BodyFitterPort):
        self.landmark_detector = landmark_detector
        self.body_fitter = body_fitter

    async def execute(self, request: BodyScanRequest) -> BodyScanResponse:
        image_bytes_list: list[bytes] = []  # TODO: fetch each url in request.image_urls

        try:
            landmarks = await self.landmark_detector.detect(image_bytes_list)
        except Exception as e:
            logger.error(f"Landmark detection failed: {e}")
            raise LandmarkDetectionError("Could not detect body landmarks") from e

        try:
            fit_result = await self.body_fitter.fit(landmarks)
        except Exception as e:
            logger.error(f"Body fitting failed: {e}")
            raise BodyFittingError("Could not fit body mesh") from e

        return BodyScanResponse(**fit_result)
