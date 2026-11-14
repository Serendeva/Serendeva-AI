"""Fake OutfitScorerPort implementation."""


class MockScorer:
    model_version = "fim-mock-0.1.0"

    async def score(self, item_ids: list[str]) -> float:
        return 0.75
