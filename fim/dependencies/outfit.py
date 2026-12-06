"""Wires the scorer chosen by settings.SCORER_ADAPTER into SuggestOutfitUseCase."""
from fim.adapters.mock.mock_scorer import MockScorer
from fim.adapters.rule_based.rule_scorer import RuleScorer
from fim.config import settings
from fim.ports.inbound.suggest_outfit_port import SuggestOutfitPort
from fim.ports.outbound.outfit_scorer import OutfitScorerPort
from fim.usecases.suggest_outfit import SuggestOutfitUseCase

_SCORERS: dict[str, type[OutfitScorerPort]] = {"rule": RuleScorer, "mock": MockScorer}


def get_scorer() -> OutfitScorerPort:
    try:
        return _SCORERS[settings.SCORER_ADAPTER]()
    except KeyError:
        # Fail at startup, not with a made-up score: polyvore and custom have no adapter yet.
        raise NotImplementedError(
            f"SCORER_ADAPTER={settings.SCORER_ADAPTER!r} has no adapter; use one of {sorted(_SCORERS)}"
        ) from None


def get_model_version() -> str:
    """The version of the scorer that get_suggest_outfit_usecase() uses."""
    return get_scorer().model_version


def get_suggest_outfit_usecase() -> SuggestOutfitPort:
    return SuggestOutfitUseCase(scorer=get_scorer())
