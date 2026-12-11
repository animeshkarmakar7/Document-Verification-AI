# LegalDocAI Evaluation Report

Generated: 2026-12-11T15:24:58.883519+00:00

## Environment

- Python: `3.14.0`; OS: `Windows-11-10.0.26300-SP0`
- CPU: `AMD Ryzen 5 4600H with Radeon Graphics` (12 logical CPUs); RAM: 15.36 GB; GPU(s): `AMD Radeon(TM) Graphics; NVIDIA GeForce GTX 1650 Ti`; PyTorch CUDA available: False
- Embeddings: `BAAI/bge-large-en-v1.5`; reranker: `cross-encoder/ms-marco-MiniLM-L6-v2`
- Clause chunks: 1200 characters; page chunks: 900 tokens / 120 overlap tokens
- Retrieval: candidate k=20, final k=5, RRF k=60; seed=42
- Gemini model: `gemini-3.6-flash`

- Package versions: torch=2.13.0, sentence-transformers=6.0.0, chromadb=1.5.9, ragas=0.4.3, pytest=9.1.1, google-genai=1.75.0, openai=2.54.0, pytesseract=0.3.13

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
| 50 | 4 | 3 | 81.781 ± 3.275 | 91.925 ± 2.497 | -12.40% |

This is page extraction, chunking, and isolated Chroma embedding/indexing. Kafka dispatch and Celery worker orchestration are not in this measurement, so this number is not a Kafka/Celery end-to-end speedup.

## Retrieval Ablation

Question set: 40 questions; 33 answerable questions. Hit@5 and MRR@10 exclude unanswerable questions. Latency is measured per query over 1 run(s).

| Retriever | Hit@k | MRR@10 | Latency p50 (ms) | Latency p95 (ms) |
|---|---:|---:|---:|---:|
| dense_only | 0.3030 | 0.2099 | 296.229 | 339.260 |
| bm25_only | 0.3030 | 0.2259 | 7.492 | 9.656 |
| hybrid_rrf | 0.3939 | 0.2439 | 297.135 | 346.365 |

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

Command: `D:\LegalDocAi\.venv\Scripts\python.exe -m pytest backend/tests tests -q`
Result: 148 passed, 0 failed, 0 errors, 2 skipped (exit code 0).

```text
..................................................................ss.... [ 48%]
........................................................................ [ 96%]
......                                                                   [100%]
============================== warnings summary ===============================
.venv\Lib\site-packages\chromadb\telemetry\opentelemetry\__init__.py:128
  D:\LegalDocAi\.venv\Lib\site-packages\chromadb\telemetry\opentelemetry\__init__.py:128: DeprecationWarning: 'asyncio.iscoroutinefunction' is deprecated and slated for removal in Python 3.16; use inspect.iscoroutinefunction() instead
    if asyncio.iscoroutinefunction(f):

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
148 passed, 2 skipped, 1 warning in 145.95s (0:02:25)
```

## Resume-safe claims

- SHA-256 dedup reduced measured embedding encoder invocations by 25.00% on a seeded 20-upload set with 5 exact re-uploads (counter wrapped `SentenceTransformer.encode`).
- A 4-process local shard worker pool changed measured 50-page extraction/chunking/indexing latency by -12.40% versus one process over 3 runs; this does not measure Kafka/Celery dispatch.
- The pytest run completed with 148 passing tests and 0 failures/errors.
- No retrieval or RAGAS quality score is presented as a resume-safe claim until the question set and clause mappings marked `needs human review` are reviewed.

## Limitations

- The 40-question evaluation set is mapped to live clauses from the repository's rent and sale fixtures. Every question is marked `needs human review`; no human review was performed by this run.
- The configured production RAGService uses Groq. Faithfulness and answer relevancy here use separate Gemini-generated evaluation answers, so they do not measure production chat responses.
- RAGAS and retrieval scores are descriptive for this small fixture set and are not production-generalization estimates.
- Kafka/Celery end-to-end timing is not claimed by the local process-pool benchmark.
