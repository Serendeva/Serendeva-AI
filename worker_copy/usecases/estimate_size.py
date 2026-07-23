"""worker/usecases/estimate_size.py — satisfies EstimateSizePort. Phase 2."""
from worker.ports.outbound.size_estimator import SizeEstimatorPort
from worker.schemas.size_estimate import EstimateSizeRequest, EstimateSizeResponse


class EstimateSizeUseCase:
    def __init__(self, estimator: SizeEstimatorPort):
        self.estimator = estimator

    async def execute(self, request: EstimateSizeRequest) -> EstimateSizeResponse:
        result = await self.estimator.estimate(request.measurements, request.vendor_size_chart_id)
        return EstimateSizeResponse(**result)
