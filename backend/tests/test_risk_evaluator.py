from unittest.mock import MagicMock

import pytest
import groq

from app.config.settings import settings
from app.models.enums import ClauseCategory, RiskLevel
from app.services.risk_evaluator import (
    ClauseRiskBatchOutput,
    ClauseRiskItem,
    InputClauseToEvaluate,
    LLMRiskEvaluator,
    RiskEvaluationError,
)


def _mock_successful_client(clause_id: str = "c1") -> MagicMock:
    client = MagicMock()
    client.chat.completions.create.return_value.choices[0].message.content = (
        '{"evaluations": [{"clause_id": "' + clause_id + '", '
        '"risk_level": "LOW", "risk_score": 0.1, '
        '"risk_reason": "Routine", "flag_type": "FAIR", '
        '"suggested_mitigation": "None"}]}'
    )
    return client


def test_evaluator_requires_groq_api_key(monkeypatch):
    monkeypatch.setattr(settings, "GROQ_API_KEY", "configured-but-fake")
    mocked_provider = _mock_successful_client()
    monkeypatch.setattr(groq, "Groq", lambda api_key: mocked_provider)
    evaluator = LLMRiskEvaluator(api_key="")
    with pytest.raises(RiskEvaluationError, match="GROQ_API_KEY is required"):
        evaluator.evaluate_batch([
            InputClauseToEvaluate(
                clause_id="c1", category=ClauseCategory.GOVERNING_LAW, text="Terms"
            )
        ])
    mocked_provider.chat.completions.create.assert_not_called()


def test_evaluator_groq_success():
    evaluator = LLMRiskEvaluator(api_key="mock_key")
    evaluator.client = _mock_successful_client()
    clauses = [InputClauseToEvaluate(
        clause_id="c1", category=ClauseCategory.TERMINATION_EXIT,
        text="Unilateral termination clause."
    )]
    results = evaluator.evaluate_batch(clauses)
    assert len(results) == 1
    assert results[0].clause_id == "c1"
    assert results[0].risk_level == RiskLevel.LOW
    assert results[0].risk_score == 0.1


def test_evaluator_retries_only_clauses_omitted_by_model():
    clauses = [
        InputClauseToEvaluate(
            clause_id="c1", category=ClauseCategory.GOVERNING_LAW, text="Clause one"
        ),
        InputClauseToEvaluate(
            clause_id="c2", category=ClauseCategory.TERMINATION_EXIT, text="Clause two"
        ),
    ]
    first = ClauseRiskBatchOutput(evaluations=[
        ClauseRiskItem(
            clause_id="c1", risk_level=RiskLevel.LOW, risk_score=0.1,
            risk_reason="Routine", flag_type="FAIR",
        )
    ])
    second = ClauseRiskBatchOutput(evaluations=[
        ClauseRiskItem(
            clause_id="c2", risk_level=RiskLevel.MEDIUM, risk_score=0.5,
            risk_reason="Requires review", flag_type="AMBIGUOUS",
        )
    ])
    router = MagicMock()
    router.groq_client = MagicMock()
    router.generate_structured.side_effect = [first, second]
    evaluator = LLMRiskEvaluator(api_key="mock_key", router=router)

    results = evaluator.evaluate_batch(clauses)

    assert [item.clause_id for item in results] == ["c1", "c2"]
    assert [item.risk_level for item in results] == [RiskLevel.LOW, RiskLevel.MEDIUM]
    assert router.generate_structured.call_count == 2
    retry_prompt = router.generate_structured.call_args.kwargs["prompt"]
    assert "Clause ID: c2" in retry_prompt
    assert "Clause ID: c1" not in retry_prompt


def test_evaluator_rejects_malformed_json():
    evaluator = LLMRiskEvaluator(api_key="mock_key")
    evaluator.client = MagicMock()
    evaluator.client.chat.completions.create.return_value.choices[0].message.content = "not json"
    with pytest.raises(RiskEvaluationError, match="structured generation failed"):
        evaluator.evaluate_batch([InputClauseToEvaluate(
            clause_id="c1", category=ClauseCategory.GOVERNING_LAW, text="Terms"
        )])


@pytest.mark.parametrize("provider_error", [ConnectionError("provider unavailable"), TimeoutError("provider timed out")])
def test_evaluator_wraps_provider_errors(provider_error):
    evaluator = LLMRiskEvaluator(api_key="mock_key")
    evaluator.client = MagicMock()
    evaluator.client.chat.completions.create.side_effect = provider_error
    with pytest.raises(RiskEvaluationError, match="structured generation failed"):
        evaluator.evaluate_batch([InputClauseToEvaluate(
            clause_id="c1", category=ClauseCategory.GOVERNING_LAW, text="Terms"
        )])

