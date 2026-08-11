"""Wires an adapter into EstimateSizeUseCase. Mock for now. Phase 2."""
from worker.usecases.estimate_size import EstimateSizeUseCase
from worker.adapters.mock.mock_size_estimator import MockSizeEstimator


def get_estimate_size_usecase() -> EstimateSizeUseCase:
    return EstimateSizeUseCase(estimator=MockSizeEstimator())
