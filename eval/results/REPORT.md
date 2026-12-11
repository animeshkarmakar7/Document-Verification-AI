# LegalDocAI Evaluation Report

Generated: 2026-12-11T17:26:18.149923+00:00

## Environment

- Python: `3.13.17`; OS: `Windows-11-10.0.26300-SP0`
- CPU: `AMD Ryzen 5 4600H with Radeon Graphics` (12 logical CPUs); RAM: 15.36 GB; GPU(s): `AMD Radeon(TM) Graphics; NVIDIA GeForce GTX 1650 Ti`; PyTorch CUDA available: False
- Embeddings: `BAAI/bge-large-en-v1.5`; reranker: `cross-encoder/ms-marco-MiniLM-L6-v2`
- Clause chunks: 1200 characters; page chunks: 900 tokens / 120 overlap tokens
- Retrieval: candidate k=20, final k=5, RRF k=60; seed=42
- Gemini model: `gemini-3.6-flash`

- Package versions: torch=2.13.0, sentence-transformers=6.0.0, chromadb=1.5.9, ragas=0.4.4, pytest=9.1.1, google-genai=1.75.0, openai=1.109.1, pytesseract=0.3.13

## SHA-256 Deduplication

Calls below are actual calls through the configured SentenceTransformer encoder, wrapped by `EmbeddingCounter`.

| Input documents | Duplicate uploads | Unique contents | Calls without dedup | Calls with dedup | Reduction |
|---:|---:|---:|---:|---:|---:|
| 20 | 5 | 15 | 20 | 15 | 25.00% |

Composition: 10 contents appeared once; 5 contents appeared twice (an original upload plus an exact re-upload).

## PDF Sharding Latency

Measured scope: PDF page extraction + chunking + isolated Chroma indexing/embedding. Worker implementation: local ProcessPoolExecutor; Kafka/Celery dispatch is not included. Source PDF: `D:\LegalDocAi\local_storage\legal-documents\documents\raw\5e0c7e4d-ec1e-4624-bda5-851ed3248dea.pdf`.

| Pages | Workers | Runs per mode | Single worker mean ± std dev (s) | Sharded mean ± std dev (s) | Improvement |
|---:|---:|---:|---:|---:|---:|
| 50 | 4 | 3 | 72.151 ± 1.667 | 95.174 ± 1.009 | -31.91% |

This is page extraction, chunking, and isolated Chroma embedding/indexing. Kafka dispatch and Celery worker orchestration are not in this measurement, so this number is not a Kafka/Celery end-to-end speedup.

## Retrieval Ablation

Question set: 40 questions; 33 answerable questions. Hit@5 and MRR@10 exclude unanswerable questions. Latency is measured per query over 1 run(s).

| Retriever | Hit@k | MRR@10 | Latency p50 (ms) | Latency p95 (ms) |
|---|---:|---:|---:|---:|
| dense_only | 0.3030 | 0.2099 | 276.207 | 324.318 |
| bm25_only | 0.3030 | 0.2259 | 7.277 | 8.749 |
| hybrid_rrf | 0.3939 | 0.2439 | 279.312 | 324.169 |

## RAGAS Evaluation

Provider/model: Google Gemini via its OpenAI-compatible API / `gemini-3.6-flash`. Scores average only successful per-question measurements; failures remain recorded and are not replaced with zero.

| Metric | Mean | Scored questions | Eligible questions |
|---|---:|---:|---:|
| context_precision | 0.8875 | 1 (3.0%) | 33 |
| context_recall | 1.0000 | 1 (3.0%) | 33 |
| faithfulness | 1.0000 | 1 (3.0%) | 33 |
| answer_relevancy | 0.8528 | 1 (3.0%) | 33 |

Gemini response cache hits in this run: 6. Raw per-question outputs are in `ragas.json`.
Answer generation scope: Gemini generated answers from retrieved contexts in the evaluation runner; this is not RAGService.chat output.; production chat model: `Groq (RAGService defaults to settings.GROQ_MODEL)`.

**Partial RAGAS run:** Gemini's free-tier daily limit of 20 Generate Content requests for this model was exhausted during question scoring. Only the reported scored-question count contributes to each mean; the remaining questions have no scores. The provider suggested retrying in approximately 16.92 hours. Increase the Gemini quota or rerun after the provider's retry window; successful answers and scores are cached.

## Pytest

Command: `C:\Users\anime\AppData\Local\pypoetry\Cache\virtualenvs\legaldocai-Q4Q1JmLv-py3.13\Scripts\python.exe -m pytest backend/tests tests -q`
Result: 146 passed, 2 failed, 0 errors, 2 skipped (exit code 1).

```text
..................................................................ss.... [ 48%]
....................................................F..F................ [ 96%]
......                                                                   [100%]
================================== FAILURES ===================================
____________________ test_evaluator_requires_groq_api_key _____________________

    def test_evaluator_requires_groq_api_key():
        evaluator = LLMRiskEvaluator(api_key="")
        evaluator.client = None
>       with pytest.raises(RiskEvaluationError):
             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
E       Failed: DID NOT RAISE RiskEvaluationError

backend\tests\test_risk_evaluator.py:10: Failed
---------------------------- Captured stderr call -----------------------------
{"timestamp": "2026-12-11T17:40:19.228910+00:00", "level": "INFO", "logger": "httpx", "message": "HTTP Request: POST https://api.groq.com/openai/v1/chat/completions \"HTTP/1.1 200 OK\""}
------------------------------ Captured log call ------------------------------
INFO     httpx:_client.py:1025 HTTP Request: POST https://api.groq.com/openai/v1/chat/completions "HTTP/1.1 200 OK"
______________ test_risk_evaluation_requires_configured_provider ______________

    def test_risk_evaluation_requires_configured_provider():
        evaluator = LLMRiskEvaluator(api_key="")
        evaluator.client = None
>       with pytest.raises(RiskEvaluationError):
             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
E       Failed: DID NOT RAISE RiskEvaluationError

backend\tests\test_risk_scorer.py:21: Failed
---------------------------- Captured stderr call -----------------------------
{"timestamp": "2026-12-11T17:40:20.767511+00:00", "level": "INFO", "logger": "httpx", "message": "HTTP Request: POST https://api.groq.com/openai/v1/chat/completions \"HTTP/1.1 200 OK\""}
------------------------------ Captured log call ------------------------------
INFO     httpx:_client.py:1025 HTTP Request: POST https://api.groq.com/openai/v1/chat/completions "HTTP/1.1 200 OK"
=========================== short test summary info ===========================
FAILED backend/tests/test_risk_evaluator.py::test_evaluator_requires_groq_api_key
FAILED backend/tests/test_risk_scorer.py::test_risk_evaluation_requires_configured_provider
2 failed, 146 passed, 2 skipped in 150.31s (0:02:30)
```

## Resume-safe claims

- SHA-256 dedup reduced measured embedding encoder invocations by 25.00% on a seeded 20-upload set with 5 exact re-uploads (counter wrapped `SentenceTransformer.encode`).
- A 4-process local shard worker pool changed measured 50-page extraction/chunking/indexing latency by -31.91% versus one process over 3 runs; this does not measure Kafka/Celery dispatch.
- No retrieval or RAGAS quality score is presented as a resume-safe claim until the question set and clause mappings marked `needs human review` are reviewed.

## Limitations

- The 40-question evaluation set is mapped to live clauses from the repository's rent and sale fixtures. Every question is marked `needs human review`; no human review was performed by this run.
- The configured production RAGService uses Groq. Faithfulness and answer relevancy here use separate Gemini-generated evaluation answers, so they do not measure production chat responses.
- RAGAS and retrieval scores are descriptive for this small fixture set and are not production-generalization estimates.
- Kafka/Celery end-to-end timing is not claimed by the local process-pool benchmark.
