# Test evidence

## Initial run with repository environment loaded
Command: `poetry run pytest backend/tests tests -q` (Python 3.13.17 virtualenv)
Exit: 1
Output: 146 passed, 2 failed, 2 skipped in 150.31s.
Failures: `backend/tests/test_risk_evaluator.py::test_evaluator_requires_groq_api_key` and `backend/tests/test_risk_scorer.py::test_risk_evaluation_requires_configured_provider`. Both sent HTTP POST requests to `https://api.groq.com/openai/v1/chat/completions` and got 200 despite tests supplying `api_key=""`.

## Safe full explicit suite
Command: `$env:PYTHONPATH='.;backend'; $env:GROQ_API_KEY=''; poetry run pytest -q backend/tests tests`
Exit: 0
Output: 148 passed, 2 skipped in 146.25s.
The environment override avoided external Groq calls. Both paths are explicitly collected because project pytest defaults only collect `backend/tests`.
