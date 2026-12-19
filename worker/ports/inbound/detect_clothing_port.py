"""Inbound port for /detect-clothing — what the route depends on."""
from typing import Protocol

from worker.schemas.clothing import ClothingDetectRequest, ClothingDetectResponse


class DetectClothingPort(Protocol):
    async def execute(self, request: ClothingDetectRequest) -> ClothingDetectResponse: ...
