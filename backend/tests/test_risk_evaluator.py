from unittest.mock import MagicMock
import pytest
from app.models.enums import ClauseCategory, RiskFlagType, RiskLevel
from app.services.risk_evaluator import ClauseRiskBatchOutput, ClauseRiskItem, InputClauseToEvaluate, LLMRiskEvaluator, RiskEvaluationError


def test_evaluator_requires_groq_api_key():
    evaluator = LLMRiskEvaluator(api_key="")
    evaluator.client = None
    with pytest.raises(RiskEvaluationError):
        evaluator.evaluate_batch([InputClauseToEvaluate(clause_id="c1", category=ClauseCategory.GOVERNING_LAW, text="Terms")])


def test_evaluator_groq_success():
    evaluator = LLMRiskEvaluator(api_key="mock_key")
    evaluator.client = MagicMock()
    evaluator.client.chat.completions.create.return_value.choices[0].message.content = '{"evaluations": [{"clause_id": "c1", "risk_level": "HIGH", "risk_score": 0.85, "risk_reason": "Unilateral termination", "flag_type": "UNFAIR_TERM", "suggested_mitigation": "Add 30 days notice"}]}'
    clauses = [InputClauseToEvaluate(clause_id="c1", category=ClauseCategory.TERMINATION_EXIT, text="Unilateral termination clause.")]
    results = evaluator.evaluate_batch(clauses)
    assert len(results) == 1
    assert results[0].clause_id == "c1"
    assert results[0].risk_level == RiskLevel.HIGH
    assert results[0].risk_score == 0.85
