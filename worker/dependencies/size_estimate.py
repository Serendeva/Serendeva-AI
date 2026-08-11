"""Wires an adapter into EstimateSizeUseCase. Mock for now. Phase 2."""
from worker.usecases.estimate_size import EstimateSizeUseCase
from worker.ports.inbound.estimate_size_port import EstimateSizePort
from worker.adapters.mock.mock_size_estimator import MockSizeEstimator


def get_estimate_size_usecase() -> EstimateSizePort:
    return EstimateSizeUseCase(estimator=MockSizeEstimator())
