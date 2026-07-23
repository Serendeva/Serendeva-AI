"""Wires both adapters into ScanBodyUseCase. Mock for now — swap for
MediaPipe + SMPL-X adapters once built."""
from worker.usecases.scan_body import ScanBodyUseCase
from worker.adapters.mock.mock_landmark_detector import MockLandmarkDetector
from worker.adapters.mock.mock_body_fitter import MockBodyFitter


def get_scan_body_usecase() -> ScanBodyUseCase:
    return ScanBodyUseCase(
        landmark_detector=MockLandmarkDetector(),
        body_fitter=MockBodyFitter(),
    )
