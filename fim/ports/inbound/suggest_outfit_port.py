"""Inbound port for /suggest-outfit."""
from typing import Protocol

from fim.schemas.outfit import OutfitSuggestRequest, OutfitSuggestResponse


class SuggestOutfitPort(Protocol):
    async def execute(self, request: OutfitSuggestRequest) -> OutfitSuggestResponse: ...
