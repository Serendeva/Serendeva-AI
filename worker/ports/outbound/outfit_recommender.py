"""Outbound port — how the worker asks the FIM to rank outfit combinations.

Adapters: adapters/fim_client/ (in_process now; http when the FIM runs as its own service).
"""
from typing import Protocol


class OutfitRecommenderPort(Protocol):
    async def rank(self, user_id: str, garment_ids: list[str], occasion: str | None,
                   weather: dict | None) -> list[tuple[list[str], float]]:
        """Returns (garment ids, score 0-1) combinations, best first."""
        ...
