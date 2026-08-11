"""Fake OutfitScorerPort implementation."""


class MockScorer:
    async def score(self, item_ids: list[str]) -> float:
        return 0.75
