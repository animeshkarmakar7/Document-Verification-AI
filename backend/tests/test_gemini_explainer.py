from unittest.mock import MagicMock
import pytest
from app.services.llm_explainer import ClauseExplanationItem, LLMExplainer, InputClauseToExplain


def test_explainer_requires_groq_key():
    explainer = LLMExplainer(api_key="")
    explainer.client = None
    clauses = [InputClauseToExplain(clause_id="doc-1-clause-0001", category="TERMINATION_EXIT", text="See above.", source_start=0, source_end=10)]
    with pytest.raises(Exception, match="GROQ_API_KEY"):
        explainer.explain_batch(clauses)


def test_explain_groq_success():
    explainer = LLMExplainer(api_key="mock_key")
    explainer.client = MagicMock()
    explainer.client.chat.completions.create.return_value.choices[0].message.content = '{"explanations": [{"clause_id": "c1", "plain_summary": "If you pay late, you owe a 10% extra fee.", "confidence": 0.92, "is_grounded": true}]}'
    clauses = [InputClauseToExplain(clause_id="c1", category="PENALTY_FEES", text="Late payment incurs a 10% surcharge.", source_start=0, source_end=36)]
    results = explainer.explain_batch(clauses)
    assert len(results) == 1
    assert results[0].clause_id == "c1"
    assert results[0].confidence == 0.92
    assert results[0].is_grounded is True


def test_readability_score_returns_float():
    explainer = LLMExplainer(api_key="")
    score = explainer.compute_readability("The party of the first part shall indemnify and hold harmless the party of the second part.")
    assert isinstance(score, float)
    assert score >= 0


def test_empty_batch_returns_empty():
    explainer = LLMExplainer(api_key="")
    explainer.client = None
    assert explainer.explain_batch([]) == []


def test_document_summary_accepts_omitted_empty_category_lists():
    explainer = LLMExplainer(api_key="mock_key")
    explainer.client = MagicMock()
    explainer.client.chat.completions.create.return_value.choices[0].message.content = (
        '{"executive_summary":"The lease sets the parties and term.",'
        '"key_points":[],"important_dates_fees":[]}'
    )
    result = explainer.generate_document_summary([
        InputClauseToExplain(
            clause_id="c1", category="OTHER",
            text="This lease agreement sets the parties and term.",
            source_start=0, source_end=48,
        )
    ])
    assert result.executive_summary == "The lease sets the parties and term."
    assert result.user_obligations == []
    assert result.user_rights == []
