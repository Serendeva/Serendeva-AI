"""Inbound port for /scan-body."""
from typing import Protocol

from worker.schemas.body_scan import BodyScanRequest, BodyScanResponse


class ScanBodyPort(Protocol):
    async def execute(self, request: BodyScanRequest) -> BodyScanResponse: ...
