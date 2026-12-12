# LLM provider behavior and tests

Passing `None` to an LLM service uses the configured provider key; passing an empty string disables provider access. Risk-evaluator provider and timeout errors, and malformed structured responses, are surfaced as `RiskEvaluationError`; the current router does not retry these calls. Pytest sets provider keys to empty values and blocks outbound requests to Groq and Gemini hosts, so tests must inject mocked clients for LLM behavior.
