"""Wires an adapter into DetectClothingUseCase. Currently mock — swap once
adapters/claude/claude_classifier.py exists, gated by settings.CLASSIFIER_ADAPTER."""
from worker.usecases.detect_clothing import DetectClothingUseCase
from worker.adapters.mock.mock_classifier import MockClassifier


def get_detect_clothing_usecase() -> DetectClothingUseCase:
    return DetectClothingUseCase(classifier=MockClassifier())
