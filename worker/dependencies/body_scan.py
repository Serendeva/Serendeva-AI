"""Wires both adapters into ScanBodyUseCase. Mock for now — swap for
MediaPipe + SMPL-X adapters once built."""
from worker.adapters.mock.mock_body_fitter import MockBodyFitter
from worker.adapters.mock.mock_landmark_detector import MockLandmarkDetector
from worker.ports.inbound.scan_body_port import ScanBodyPort
from worker.usecases.scan_body import ScanBodyUseCase


def get_scan_body_usecase() -> ScanBodyPort:
    return ScanBodyUseCase(
        landmark_detector=MockLandmarkDetector(),
        body_fitter=MockBodyFitter(),
    )
