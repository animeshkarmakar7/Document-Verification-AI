from unittest.mock import MagicMock

import pytest
import groq

from app.config.settings import settings
from app.models.enums import ClauseCategory, RiskLevel
from app.services.risk_evaluator import (
    InputClauseToEvaluate,
    LLMRiskEvaluator,
    RiskEvaluationError,
)


def test_score_batch_uses_groq_risk_evaluator():
    evaluator = LLMRiskEvaluator(api_key="test-key", model_name="llama-3.1-8b-instant")
    evaluator.client = MagicMock()
    evaluator.client.chat.completions.create.return_value.choices[0].message.content = (
        '{"evaluations": [{"clause_id": "doc-1-clause-0001", '
        '"risk_level": "HIGH", "risk_score": 0.85, '
        '"risk_reason": "Unilateral termination without prior written notice.", '
        '"flag_type": "ONE_SIDED", "suggested_mitigation": "Add notice"}]}'
    )
    results = evaluator.evaluate_batch([InputClauseToEvaluate(
        clause_id="doc-1-clause-0001", category=ClauseCategory.TERMINATION_EXIT,
        text="Landlord may terminate immediately."
    )])
    assert len(results) == 1
    assert results[0].risk_level == RiskLevel.HIGH
    assert results[0].risk_score == 0.85


def test_risk_evaluation_requires_configured_provider(monkeypatch):
    monkeypatch.setattr(settings, "GROQ_API_KEY", "configured-but-fake")
    mocked_provider = MagicMock()
    monkeypatch.setattr(groq, "Groq", lambda api_key: mocked_provider)
    evaluator = LLMRiskEvaluator(api_key="")
    with pytest.raises(RiskEvaluationError, match="GROQ_API_KEY is required"):
        evaluator.evaluate_batch([InputClauseToEvaluate(
            clause_id="c1", category=ClauseCategory.GOVERNING_LAW, text="Terms"
        )])
    mocked_provider.chat.completions.create.assert_not_called()

