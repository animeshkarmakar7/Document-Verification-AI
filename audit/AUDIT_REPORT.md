# LegalDocAI Repository Audit

Audit date: 2026-12-12. Scope: read-only source/configuration/runtime/data inspection plus review of saved evaluation outputs. Application source was not changed. Additions are under `/audit` only.

## Executive summary

The repository has a recognizable document ingestion and RAG pipeline, with upload SHA-256 uniqueness, transactional job/outbox persistence, Kafka ingestion, Celery page-shard processing, clause indexing and hybrid retrieval. Current evaluation artifacts support a few tightly scoped measured claims, but not broad production claims. In particular, the 50-page local sharding benchmark was slower with 4 processes, retrieval gold mappings contain likely defects, RAGAS has only one score per metric, the production Docker image lacks `tiktoken` needed by the page splitter, and the default test run made live Groq calls because empty API keys fall back to `.env` settings.

The audit did not kill workers, restart Redis, mutate production-like dev records, upload new documents, or trigger external LLM calls. Those failure-mode experiments would affect the shared running development stack and were left as explicit not-run items.

## 1. Architecture and source map

| Concern | Location and behavior |
|---|---|
| Main/legacy APIs | `backend/app/main.py:64-74` mounts CQRS commands and legacy routers. Main command upload is `backend/app/api/commands.py:46-64`; legacy upload is `backend/app/api/upload.py:16-40` and does not enqueue ingestion. |
| Upload, hash, dedup | `backend/app/services/upload_service.py:40-66` validates content, computes hash, returns existing record on match; `:68-110` writes a UUID-named object; `:114-150` commits and handles uniqueness races/MinIO cleanup. SHA-256 streaming implementation is `backend/app/services/hash_service.py:6-32`; unique DB index is `backend/app/models/document.py:57-60` and migration `backend/alembic/versions/37b909...py:19-22`. |
| Transactional enqueue/outbox | `backend/app/cqrs/commands.py:71-140` creates/reuses ingestion jobs, writes outbox event, commits before Kafka publish, then falls back to Celery. Repository/model persistence is `backend/app/repositories/ingestion_repository.py:54-59` and `backend/app/models/ingestion.py:56-...`. The codebase search found outbox creation/marking but no polling dispatcher (`rg` output recorded in finding A-05). |
| Kafka/Celery | `backend/app/services/kafka_service.py:40-75,109-166` configures acks/idempotence/retries, waits for publish and has DLQ helper. `backend/app/workers/kafka_ingestion_consumer.py:18-36,39-82,111-118` consumes document-ingest events, creates page shards, publishes page-shard topic entries, directly dispatches Celery tasks and commits consumed messages. Compose defines only CPU worker `backend/docker-compose.yml:95-102` (command subscribes to `celery,cpu`, concurrency 4). Queues and task policy: `backend/app/workers/celery_app.py:20-39`; retries: `backend/app/workers/tasks.py:15-20,105-110`. |
| PDF page chunking | `backend/app/services/pdf_sharding_service.py:29-72` makes configured page ranges (default 50; `backend/app/config/settings.py:31-54`). `backend/app/services/page_shard_processor.py:44-52` uses a 900-token/120-overlap tiktoken splitter; `:56-88` extracts per-page chunks/IDs/metadata, `:96-102` invokes local OCR helper, `:114-116` normalizes chunk hash. |
| OCR and clause chunking | `backend/app/services/ocr_extractor.py:44-96,105-136` extracts PDF text then Tesseract for blank pages. `backend/app/services/ocr_service.py:32-114` persists OCR text/layout. `backend/app/services/clause_segmenter.py:7-45,73-115,189-210` recognizes clause/paragraph structure and preserves source offsets; max clause size is 3000 chars. `backend/app/services/vector_store_service.py:300-350,352-447` structure-aware clause chunks (1200 chars), offsets and IDs; page provenance is currently set to zero. |
| Embedding/indexing | `backend/app/services/vector_store_service.py:37-44,217-236` cached SentenceTransformer loader/default device; `:449-552` indexes new clause chunks, updates metadata and deletes stale clause chunks; `:554-609` inserts extracted page chunks but does not remove stale IDs. Encode calls are at `:510` and query encoding at `:630`. Persistent clause/page collections are `:151-189`. |
| Retrieval/RAG | `backend/app/services/rag_service.py:131-140` calls clause indexing and hybrid search; answer generation/citation validation is around `:211-335,371-405`. Dense/BM25/RRF and production cross-encoder reranking are `backend/app/services/vector_store_service.py:706-789`; reranker configuration/truncation at `:37-44`. The page-shard collection is not called by the RAG service path. |
| LLM/risk | `backend/app/services/llm_router.py:18-38,44-107` creates provider client, generates and parses validated JSON but has no retry. Classifier prompt/schema is `backend/app/services/llm_classifier.py:19-30,62-124`. Explanation model/batching/prompts are `backend/app/services/llm_explainer.py:21-54,107-225`. Risk model uses LLM output: `backend/app/services/risk_evaluator.py:56-116`; `:62` uses `api_key or settings.GROQ_API_KEY`, so explicit empty does not disable configured key. |
| Cache | `backend/app/services/redis_cache_service.py:8-50` implements namespaced TTL cache, but code search found no call sites beyond the class. Redis is configured for app cache plus separate Celery broker/result DBs in compose/settings. |

### Observed ingestion sequence

```mermaid
sequenceDiagram
    participant Client
    participant API as CQRS upload API
    participant DB as PostgreSQL
    participant Obj as Object storage
    participant Kafka
    participant Consumer as Ingestion consumer
    participant Celery
    participant Worker as Page shard task
    participant OCR as OCR/Clause/Vector services
    Client->>API: PDF upload
    API->>Obj: Store original under generated key
    API->>DB: SHA-256 unique document + job/outbox commit
    API->>Kafka: Publish document-ingest event (Celery fallback)
    Kafka->>Consumer: Consume and create page shard rows
    Consumer->>Kafka: Publish page-shard topic event
    Consumer->>Celery: Directly enqueue process_page_shard
    Celery->>Worker: Process shard
    Worker->>OCR: Extract text/chunks and index page chunks
    Worker->>DB: Mark shard/job progress
    Worker->>Celery: Queue document analysis when shards finish
    Celery->>OCR: OCR/clauses/classification/risk/explanation and clause indexing
```

Caveat: Kafka `pdf.page.shards` messages appear publish-only in the repository; the consumer directly enqueues Celery tasks. See A-04.

## 2. Feature status

| Feature | Status | Evidence / qualification |
|---|---|---|
| Content SHA-256 and DB uniqueness | Implemented | HashService plus unique indexed column; upload path returns prior doc. |
| Cross-upload embedding reuse | Not demonstrated | Upload dedup prevents repeated ingest for an identical document record; chunk indexing only reuses IDs inside the same document. No content embedding cache across different docs was found. Synthetic embedding counter result is below. |
| OCR | Implemented with limitations | PDF text extraction and fallback Tesseract; no confidence gate or OCR quality benchmark against rendered pages. DB sample has generic provider label. |
| Clause segmentation | Implemented | Structured heuristics with character offsets; no precision/recall benchmark. |
| Page chunking | Implemented; production container blocked | Splitter requires tiktoken, absent in current backend container. |
| Embeddings | Implemented | SentenceTransformer model; no explicit device/batch size/normalization at call site. CPU host benchmark; CUDA unavailable. |
| Dense + BM25 + RRF | Implemented | RRF supports optional reranker; current saved ablation excludes production reranked variant. |
| Citation validation | Implemented | RAG response proof quotes validated against clause source text/offsets. |
| Cache | Partial | Redis cache helper exists; no active application call sites found. |
| Kafka/Celery sharding | Partial | Kafka document event consumer dispatches Celery directly; shard-topic appears unconsumed; compose only has CPU worker. |
| LLM classification/explanation/risk | Implemented with reliability gaps | Structured schemas/prompts exist; no general retry for router parse/provider failures. Risk labels are model-produced, no calibrated labeled set. |
| RAGAS eval | Partial/not decision-grade | Persisted score rows have 1/33 answerable coverage per metric and quota exhaustion. |

## 3. Audit findings

Effort is a rough engineering sizing, not a measured duration.

| ID / severity | Issue | Evidence | Recommended fix | Effort |
|---|---|---|---|---|
| A-01 CRITICAL | Production page-shard splitting fails in the running Docker image because the invoked splitter requires `tiktoken`, which is missing. | `backend/app/services/page_shard_processor.py:44-52`; `backend/Dockerfile:15-17` installs main deps only. Runtime check recorded in `audit/results/runtime_checks.md`: splitter initialization raises `ImportError: Could not import tiktoken`. | Add compatible `tiktoken` to main/runtime dependency set and lock/build image; add an image-level splitter smoke test. | S |
| A-02 HIGH | Default pytest run can call live Groq unexpectedly; explicit empty key falls back to `.env`. | `backend/app/services/risk_evaluator.py:56-67`; `.env` load `backend/app/config/settings.py:56-61`; tests expect no-key error at `backend/tests/test_risk_evaluator.py:7-11` and `backend/tests/test_risk_scorer.py:18-23`; exact two 200 responses in `audit/results/test_evidence.md`. | Treat `api_key is None` as “use configured key”; empty string should disable provider. Mock provider in unit tests and make test env explicitly offline. | S |
| A-03 HIGH | Retrieval gold set has likely wrong source mappings and unanswerable labels, undermining quality metrics. | `audit/results/eval_artifact_check.json`: 12 answerable rows fail numeric/number-word-to-excerpt heuristic; g01_009 retrieves address though marked unanswerable; g01_010 retrieves 60-day notice though marked unanswerable. All 40 questions marked needs human review in `eval/eval_questions.json`. | Human review each Q, fix source clause IDs/excerpts and answerability, then rerun retrieval and RAGAS. | M |
| A-04 HIGH | Shard topic messages appear to have no subscriber, while the ingestion consumer directly dispatches Celery. | `backend/app/workers/kafka_ingestion_consumer.py:39-82,111-118`; repository search output in `audit/results/runtime_checks.md` shows topic consume config only for document-ingest topic. | Choose a single dispatch path: consume shard topic into Celery or remove redundant publish; document ordering/commit guarantees and test redelivery/idempotency. | M |
| A-05 HIGH | Outbox rows have no discovered background retry dispatcher, so failed Kafka and Celery publication can leave committed events pending indefinitely. | `backend/app/cqrs/commands.py:107-140`; `backend/app/repositories/ingestion_repository.py:54-59`; search evidence in `audit/results/runtime_checks.md`. | Add scheduled outbox scanner with bounded retry/backoff and alerting; test crash between commit and publish. | M |
| A-06 HIGH | Only CPU Celery worker is defined, but GPU-routed events are supported; these may remain queued without a GPU worker. | `backend/app/cqrs/commands.py:71-72`; routing in `backend/app/services/ingestion_worker_service.py:112-154`; compose CPU queue command at `backend/docker-compose.yml` around worker block. | Either define GPU worker in deployment or route GPU jobs to supported CPU task; add queue-depth health checks. | M |
| A-07 HIGH | Page chunk records lack page provenance in live clauses; audit sample found 0/148 chunk metadata rows complete with document/source offsets/chunk index/nonzero page range; all 148 lacked page range. | `backend/app/services/vector_store_service.py:300-350`; measured `audit/results/live_chunk_quality.json`; clause model has source offsets but no page field. | Preserve page mapping from OCR layout through clause segmentation/chunking and add validation. | M |
| A-08 MEDIUM | Extracted page chunk indexing only adds new IDs and does not remove stale chunks after reprocessing. | `backend/app/services/vector_store_service.py:554-609` compared with clause indexing delete path `:449-552`. | Reconcile expected IDs per document/shard and delete stale entries transactionally after successful replacement. | M |
| A-09 MEDIUM | Redis cache helper is not integrated into request/retrieval/embedding path. | `backend/app/services/redis_cache_service.py:8-50`; search found no call sites. | Wire cache with document/model/version-aware keys and invalidation, or remove unused dependency/claims. | M |
| A-10 MEDIUM | Chunk quality evidence shows 26/148 chunks under 100 characters, two apparent sentence-boundary truncations, and no page provenance. | `audit/results/live_chunk_quality.json`; heuristic is noted in artifact, not a semantic correctness test. | Review samples in `audit/results/chunk_samples.md`; tune boundary handling and evaluate on a human-labeled set. | M |
| A-11 MEDIUM | Retrieval benchmark evaluates one pass and three retrievers; production cross-encoder reranking is omitted and latency p95 is over only 40 per-query timings. | `eval/retrieval_benchmark.py` uses `VARIANTS=(dense_only,bm25_only,hybrid_rrf)` and defaults `runs=1`; production reranker in `backend/app/services/vector_store_service.py:735-789`. | Add hybrid-reranked arm, warm/cold separation, repeated runs and confidence intervals; keep query-level raw outputs. | M |
| A-12 MEDIUM | Evaluation question ground truth provenance is incomplete and answer rows are labeled for review; no resume-grade quality conclusions. | `eval/eval_questions.json` provenance field; `audit/results/eval_artifact_check.json`. | Replace inferred mappings with reviewed ground truth and record reviewer/date/source. | M |
| A-13 MEDIUM | RAGAS scores are not statistically useful: each metric has 1 of 33 eligible questions (3.03%) due Gemini quota exhaustion; generator/judge are not production RAG. | `eval/results/ragas.json` summarized in `eval/results/results.json`; RAGAS runner config `eval/ragas_benchmark.py:50-115,146-156`; production chat uses Groq via `backend/app/services/rag_service.py`. | Run after quota is available with cached, bounded retries; ideally evaluate captured production answers and report coverage/uncertainty. | M |
| A-14 MEDIUM | Dedup “embedding savings” result uses synthetic upload contents/helper, not UploadService or production ingestion; it counts encoder calls but not actual pipeline behavior. | `eval/dedup.py` hashes byte strings and calls injected encoder; saved `dedup.json` says 20/5/15 and 20 vs 15 calls. Production same-content upload returns existing record before enqueue (`upload_service.py:40-66`). | Keep claim explicitly scoped to synthetic counter harness; add isolated DB/service integration benchmark before claiming production savings. | M |
| A-15 MEDIUM | Sharded local benchmark regresses latency and does not measure Kafka/Celery. Latest `eval/results/results.json`: sequential mean 72.151s, 4-worker mean 95.174s, −31.91% “improvement” (slower). | `eval/sharding_benchmark.py` uses local `ProcessPoolExecutor`, measures extraction/chunking/isolated Chroma indexing; persisted arrays/results in `eval/results/results.json`. A previous artifact differs; see data consistency note. | Fix benchmark lifecycle/embedding CPU oversubscription, compare equivalent warmed state, rerun 3–5 runs, and separately instrument actual Kafka/Celery end-to-end. | M |
| A-16 LOW | Pytest default discovery omits repository-root `tests/`; run_all invokes both paths but project default only backend tests. | `pyproject.toml:61-63`; `eval/run_all.py:_run_test_suite` calls both paths. | Set `testpaths = ["backend/tests", "tests"]` or standardize command. | S |
| A-17 LOW | LLM behavior/repeatability and risk calibration remain unverified; no repeated prompt sensitivity suite was run. | LLM calls are in `backend/app/services/llm_router.py:44-107`; risk prompt in `backend/app/services/risk_evaluator.py:77-116`; no labeled risk truth set located. | Add mocked contract tests and separately run a versioned, budget-capped provider study with repeated prompts and reviewed labels. | M |

## 4. Measured experiment results

All numbers below are copied from saved results, not invented. Environment in `eval/results/results.json`: Python 3.13.17, Windows 11, AMD Ryzen 5 4600H, 12 logical CPUs, 15.36 GB RAM, AMD Radeon + NVIDIA GTX 1650 Ti; PyTorch CUDA unavailable. Embedding `BAAI/bge-large-en-v1.5`; reranker `cross-encoder/ms-marco-MiniLM-L6-v2`; clause chunk max 1200 chars; page splitter 900 tokens/120 overlap; candidate k=20, final k=5, RRF k=60; seed 42; Gemini `gemini-3.6-flash`. Package versions are recorded in `eval/results/results.json`.

### Dedup

| Documents | Duplicate uploads | Unique content | Encoder calls off | Encoder calls on | Reduction |
|---:|---:|---:|---:|---:|---:|
| 20 | 5 | 15 | 20 | 15 | 25.00% |

The set composition was 10 contents appearing once and 5 appearing twice. `EmbeddingCounter` wraps actual `SentenceTransformer.encode` invocations. Scope is the seeded synthetic helper; it does not demonstrate calls saved in the production API path.

### PDF processing/sharding

| Pages | Process workers | Runs/mode | Sequential mean ± sample SD | Local pool mean ± sample SD | Change vs sequential |
|---:|---:|---:|---:|---:|---:|
| 50 | 4 | 3 | 72.151 ± 1.667 s | 95.174 ± 1.009 s | −31.91% |

The metric is PDF page extraction + chunking + isolated Chroma indexing/embedding, using `ProcessPoolExecutor`; it excludes Kafka and Celery. Negative improvement means slower. There is a saved-artifact discrepancy: `audit/results/eval_artifact_check.json` was generated against an older sharding record (81.781 vs 91.925 s, −12.40%) while current aggregate `eval/results/results.json` says 72.151 vs 95.174 s, −31.91%. The discrepancy is not explained by the artifacts; use the current JSON as the latest result but do not use either for a resume claim until the benchmark is rerun and artifacts are regenerated atomically.

### Retrieval ablation

| Retriever | Hit@5 | MRR@10 | p50 ms | p95 ms |
|---|---:|---:|---:|---:|
| Dense only | 0.3030 | 0.2099 | 296.229 | 339.260 |
| BM25 only | 0.3030 | 0.2259 | 7.492 | 9.656 |
| Hybrid RRF | 0.3939 | 0.2439 | 297.135 | 346.365 |

40 questions (33 marked answerable), one retrieval run per query; metrics exclude unanswerable items for Hit/MRR. First five queries’ stored ranks/hits were recomputed and match, per `audit/results/eval_artifact_check.json`. However, 12 numeric/number-word source-excerpt checks fail and 2 unanswerable rows retrieve their answer cues, so quality metrics are provisional and not resume-safe. Production reranker was not included.

### RAGAS

| Metric | Saved mean | Scored / eligible | Coverage |
|---|---:|---:|---:|
| Context precision | 0.8875 | 1 / 33 | 3.03% |
| Context recall | 1.0000 | 1 / 33 | 3.03% |
| Faithfulness | 1.0000 | 1 / 33 | 3.03% |
| Answer relevancy | 0.8528 | 1 / 33 | 3.03% |

These are persisted partial-run values, not a complete evaluation. Gemini daily quota exhausted; remaining rows are null/error states. The RAGAS runner generates answers with Gemini and uses a Gemini-backed judge; it does not score production `RAGService.chat` answers. Do not claim these as product quality scores.

### Live sample inventory and chunk review

Read-only Postgres snapshot: 3 PDF rows, statuses `CLAUSES_SEGMENTED` (2) and `EXPLAINED` (1); 3 OCR rows; 145 clauses; 2 ingestion jobs. The two multipage legal agreements total 13 pages (10 and 3 pages); there is also a one-page unrelated résumé/CV record, excluded from legal text samples. Chunk helper generated 148 chunks across those three documents. Of these, 26 are under 100 chars, median 163.5 chars, p95 549 chars, max 1181 chars; 0 exceed 1200 chars. 148/148 lack usable page range metadata. Exact source-offset provenance matched 148/148. Ten OCR page samples and ten chunk samples with neighbors are in `audit/results/ocr_page_samples.md` and `audit/results/chunk_samples.md`. They contain excerpts from the stored legal fixtures. Visual source-PDF comparison was not done; OCR accuracy is unverified.

## 5. Test results

| Run | Result | Interpretation |
|---|---|---|
| Default repository environment | 146 passed, 2 failed, 2 skipped | Two tests expected no provider key but called Groq successfully; evidence in `audit/results/test_evidence.md`. |
| Explicit full paths, external key disabled | 148 passed, 2 skipped | `PYTHONPATH=.;backend`, `GROQ_API_KEY=''`, `pytest -q backend/tests tests`; safe repeatable suite result in `audit/results/test_evidence.md`. |

The 148 passing tests are the final count for this explicit offline-safe invocation. This does not claim the default environment is clean.

## 6. Failure-mode and additional experiment status

| Experiment | Status | Reason/evidence |
|---|---|---|
| Duplicate upload behavior in synthetic counter harness | Measured | See dedup table; not a production integration test. |
| Actual upload with identical bytes through live API | Not run | Would mutate shared Postgres/object storage and enqueue tasks. |
| Kill Celery worker mid-shard / retry behavior | Not run | Shared running dev worker; interruption would affect active services. Retry/backoff source was inspected. |
| Redis restart / broker outage | Not run | Shared app cache/Celery broker; would interrupt live development tasks. |
| Kafka broker outage / outbox replay | Not run | Shared Kafka and no isolated staging topology. |
| Cold vs warm model, repeated LLM prompt sensitivity, risk label repeatability | Not measured | No isolated model fixture / reviewed labels; external provider budget intentionally not consumed. |
| OCR page visual correctness | Not measured | No rendered-page comparison/manual adjudication. |
| Actual Kafka/Celery sharding latency | Not measured | Existing benchmark is local process pool only. |

## 7. Highest priority fixes

1. Install and pin `tiktoken` in runtime dependencies, rebuild image, smoke-test splitter in that image.
2. Fix empty Groq key semantics and mock provider calls in unit tests so ordinary pytest does not use secrets/network.
3. Human-review and repair every eval question, answerability label, source reference, and relevant clause ID before using retrieval metrics.
4. Make the Kafka page-shard topic either an actual queue boundary with a consumer or remove the duplicate publish; add a durable outbox poller.
5. Add GPU queue worker or route unsupported GPU tasks to CPU, then verify compose service coverage.
6. Carry page provenance into clause/chunk metadata and reconcile stale page-chunk IDs on reindex.
7. Rerun evaluation against production reranked retrieval and production RAG answers, with enough RAGAS coverage and immutable artifact snapshots.
8. Rework benchmark to compare equivalent cold/warm conditions, repeat, report confidence intervals, and measure actual Kafka/Celery timing separately.

## Resume-safe claims

Only the following narrow statements are supported by saved measurements:

- “In a seeded synthetic 20-upload dedup harness containing 5 exact duplicate re-uploads, a wrapper counted 20 encoder calls with dedup disabled and 15 with dedup enabled (25% fewer calls).” Measured using `EmbeddingCounter` in the synthetic `eval/dedup.py` helper and recorded in `eval/results/dedup.json`. This is not a production upload savings claim.
- “The repository’s explicit offline-safe pytest invocation completed with 148 passed and 2 skipped.” Measured with both test directories and external Groq credentials disabled; exact command/output in `audit/results/test_evidence.md`.

Do not use retrieval quality, RAGAS, or sharding performance as resume claims until the gold set is fixed, full RAGAS coverage is available, and the sharding artifacts are reconciled/rerun.
