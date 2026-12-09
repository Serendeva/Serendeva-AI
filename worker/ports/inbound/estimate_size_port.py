"""Inbound port for /estimate-size. Phase 2."""
from typing import Protocol

from worker.schemas.size_estimate import EstimateSizeRequest, EstimateSizeResponse


class EstimateSizePort(Protocol):
    async def execute(self, request: EstimateSizeRequest) -> EstimateSizeResponse: ...
