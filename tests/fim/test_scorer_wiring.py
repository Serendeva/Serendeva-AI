from __future__ import annotations

import pytest

from fim.adapters.mock.mock_scorer import MockScorer
from fim.adapters.rule_based.rule_scorer import RuleScorer
from fim.config import settings
from fim.dependencies.outfit import get_model_version, get_scorer


def test_the_rule_scorer_is_the_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "SCORER_ADAPTER", "rule")
    assert isinstance(get_scorer(), RuleScorer)
    assert get_model_version() == RuleScorer.model_version


def test_the_mock_can_be_selected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "SCORER_ADAPTER", "mock")
    assert isinstance(get_scorer(), MockScorer)


@pytest.mark.parametrize("name", ["polyvore", "custom", "nonsense"])
def test_an_adapter_that_does_not_exist_fails_loudly(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    monkeypatch.setattr(settings, "SCORER_ADAPTER", name)
    with pytest.raises(NotImplementedError):
        get_scorer()
