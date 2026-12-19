"""POST /suggest-outfit — 0.5-1 second."""
from fastapi import APIRouter, Depends, HTTPException

from fim.dependencies.outfit import get_suggest_outfit_usecase
from fim.ports.inbound.suggest_outfit_port import SuggestOutfitPort
from fim.schemas.outfit import OutfitSuggestRequest, OutfitSuggestResponse
from shared.exceptions import SerendevaException

router = APIRouter(prefix="/suggest-outfit", tags=["outfit"])


@router.post("", response_model=OutfitSuggestResponse)
async def suggest_outfit(
    request: OutfitSuggestRequest,
    usecase: SuggestOutfitPort = Depends(get_suggest_outfit_usecase),
) -> OutfitSuggestResponse:
    try:
        return await usecase.execute(request)
    except SerendevaException as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
