"""Wires an adapter into SuggestOutfitUseCase. Mock for now — swap for
adapters/rule_based/rule_scorer.py once built, gated by settings.SCORER_ADAPTER."""
from fim.adapters.mock.mock_scorer import MockScorer
from fim.ports.inbound.suggest_outfit_port import SuggestOutfitPort
from fim.ports.outbound.outfit_scorer import OutfitScorerPort
from fim.usecases.suggest_outfit import SuggestOutfitUseCase


def get_scorer() -> OutfitScorerPort:
    return MockScorer()


def get_model_version() -> str:
    """The version of the scorer that get_suggest_outfit_usecase() uses."""
    return get_scorer().model_version


def get_suggest_outfit_usecase() -> SuggestOutfitPort:
    return SuggestOutfitUseCase(scorer=get_scorer())
