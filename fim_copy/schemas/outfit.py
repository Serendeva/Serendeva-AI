"""fim/schemas/outfit.py — POST /suggest-outfit shapes."""
from pydantic import BaseModel


class OutfitSuggestRequest(BaseModel):
    user_id: str
    wardrobe_item_ids: list[str]
    event_formality: str | None = None   # e.g. "casual", "business", "formal"
    weather: dict | None = None


class OutfitCombo(BaseModel):
    item_ids: list[str]
    score: float


class OutfitSuggestResponse(BaseModel):
    suggestions: list[OutfitCombo]
