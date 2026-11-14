from unittest.mock import MagicMock
import pytest
from app.models.enums import ClauseCategory
from app.services.llm_classifier import ClassificationError, LLMClassifier


def test_classify_batch_success(monkeypatch):
    classifier = LLMClassifier(api_key="test-key", model_name="llama-3.1-8b-instant")
    mock_client = MagicMock()
    mock_client.chat.completions.create.return_value.choices[0].message.content = '{"classifications": [{"clause_id": "doc-1-clause-0001", "category": "PAYMENT_TERMS", "reasoning": "Rent payment terms"}, {"clause_id": "doc-1-clause-0002", "category": "TERMINATION_EXIT", "reasoning": "Termination notice"}]}'
    classifier.client = mock_client
    clauses = [
        {"clause_id": "doc-1-clause-0001", "heading": "1. Rent", "text": "Tenant pays monthly."},
        {"clause_id": "doc-1-clause-0002", "heading": "2. Term", "text": "Either party may terminate."},
    ]
    results = classifier.classify_batch(clauses)
    assert len(results) == 2
    assert results[0].clause_id == "doc-1-clause-0001"
    assert results[0].category == ClauseCategory.PAYMENT_TERMS
    assert results[1].clause_id == "doc-1-clause-0002"
    assert results[1].category == ClauseCategory.TERMINATION_EXIT


def test_classify_batch_empty():
    classifier = LLMClassifier(api_key="test-key")
    assert classifier.classify_batch([]) == []


def test_classify_batch_handles_missing_api_key(monkeypatch):
    classifier = LLMClassifier(api_key="", model_name="llama-3.1-8b-instant")
    with pytest.raises(ClassificationError):
        classifier.classify_batch([{"clause_id": "c1", "text": "text"}])


def test_classify_batch_api_error_raises_classification_error(monkeypatch):
    classifier = LLMClassifier(api_key="test-key")
    mock_client = MagicMock()
    mock_client.chat.completions.create.side_effect = Exception("API rate limit")
    classifier.client = mock_client
    with pytest.raises(ClassificationError):
        classifier.classify_batch([{"clause_id": "c1", "text": "text"}])
