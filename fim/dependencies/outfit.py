"""Wires an adapter into SuggestOutfitUseCase. Mock for now — swap for
adapters/rule_based/rule_scorer.py once built, gated by settings.SCORER_ADAPTER."""
from fim.usecases.suggest_outfit import SuggestOutfitUseCase
from fim.ports.inbound.suggest_outfit_port import SuggestOutfitPort
from fim.adapters.mock.mock_scorer import MockScorer


def get_suggest_outfit_usecase() -> SuggestOutfitPort:
    return SuggestOutfitUseCase(scorer=MockScorer())
