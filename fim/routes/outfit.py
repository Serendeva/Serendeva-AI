"""POST /suggest-outfit — 0.5-1 second."""
from fastapi import APIRouter, Depends, HTTPException
from fim.schemas.outfit import OutfitSuggestRequest, OutfitSuggestResponse
from fim.usecases.suggest_outfit import SuggestOutfitUseCase
from fim.dependencies.outfit import get_suggest_outfit_usecase
from shared.exceptions import SerendevaException

router = APIRouter(prefix="/suggest-outfit", tags=["outfit"])


@router.post("", response_model=OutfitSuggestResponse)
async def suggest_outfit(
    request: OutfitSuggestRequest,
    usecase: SuggestOutfitUseCase = Depends(get_suggest_outfit_usecase),
) -> OutfitSuggestResponse:
    try:
        return await usecase.execute(request)
    except SerendevaException as e:
        raise HTTPException(status_code=400, detail=str(e))
