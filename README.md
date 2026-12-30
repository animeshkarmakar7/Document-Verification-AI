# LegalDocAI

**Read a contract in plain English, then check each answer against the original text.**

LegalDocAI turns PDFs and scanned images into a searchable document review workspace. It combines optical character recognition (OCR), clause analysis and retrieval-augmented generation (RAG) to help readers understand agreements before making decisions.

[Architecture](#architecture) · [Quick start](#quick-start) · [Evaluation](#evaluation) · [Operations](#operations-and-deployment) · [Screenshots](#product-tour)

## Problem statement

A tenant looking for an inspection notice period may find a number in one sentence and an emergency exception in the next. A keyword search can miss the relevant wording. A summary that drops the exception can change the meaning of the agreement.

## Objective

Give individuals and small teams a first pass through unfamiliar contracts. A reader should be able to identify obligations, costs, deadlines and exceptions, see which provisions warrant closer review, and verify the wording behind an answer.

## Solution

1. **Upload a document.** The API validates the file, computes a SHA-256 fingerprint and records the document ID, metadata and storage location.
2. **Read the overview.** Review the document summary before exploring individual provisions.
3. **Inspect clauses.** Compare the original wording with classifications, explanations and risk indicators. Use the source text to check exceptions and qualifications.
4. **Ask a question.** Hybrid search selects passages from the active document. The assistant returns an answer with supporting quotations or can abstain when the evidence is insufficient.

> **Example review question**
>
> “How much notice must the landlord give before entering, and when does that rule change?”
>
> Check the cited clause for both the ordinary notice period and any exceptions. A matching quote verifies the source wording. It does not establish that the interpretation is legally correct.

## Product tour

[![Executive summary and contract review dashboard](docs/screenshots/01-executive-summary.jpeg)](docs/screenshots/01-executive-summary.jpeg)

[Core provisions](docs/screenshots/02-core-document-provisions.jpeg) · [Obligations](docs/screenshots/03-contractual-obligations.jpeg) · [Extracted clauses](docs/screenshots/04-extracted-provisions.jpeg) · [Risk analysis](docs/screenshots/05-risk-analysis.jpeg)

## Architecture

```mermaid
flowchart TD
    UI[Streamlit] --> API[FastAPI commands and queries]
    API -->|Original file| S3[(RustFS / S3)]
    API -->|Metadata, job and outbox| DB[(PostgreSQL)]
    API -->|Ingestion event| K[Kafka]
    DB --> O[Outbox dispatcher]
    O -->|Retry publication| K
    K --> C[Ingestion consumer]
    C -->|Page shard tasks| R[(Redis broker)]
    R --> W[Celery workers]
    W -->|Read source| S3
    W -->|Shard status| DB
    W -->|After shard completion| A[Document analysis]
    A --> T[Text extraction and OCR]
    T --> L[Clause segmentation]
    L --> E[BGE embeddings]
    E --> V[(ChromaDB)]
    L --> F[Classification, risk and explanations]
    F --> DB
    API -->|Document question| H[Hybrid retrieval]
    V -->|Dense candidates| H
    DB -->|Clause text for BM25| H
    H --> X[RRF and cross-encoder]
    X -->|Ranked source passages| G[Groq]
    G --> Q[Citation validation]
    Q --> UI
```

[Original architecture diagram](docs/architecture.png) · [Retrieval design notes](docs/retrieval-pipeline.md)

### Upload and ingestion

The [command handler](backend/app/cqrs/commands.py) coordinates upload and event publication. The database holds the ingestion job and outbox record. The [outbox dispatcher](backend/app/services/outbox_dispatcher.py) retries pending publications. The [Kafka consumer](backend/app/workers/kafka_ingestion_consumer.py) plans page ranges and submits Celery tasks through Redis.

The [workers](backend/app/workers/tasks.py) track shard completion and dispatch document analysis. The [analysis service](backend/app/services/ingestion_worker_service.py) runs OCR, segmentation, indexing, classification, risk scoring and explanation. Shard completion alone does not mean the document is ready for chat. The default Compose shard size is 50 pages, so a short lease generally fits in one shard.

### Chunking and retrieval

- **Preserve structure.** The [clause segmenter](backend/app/services/clause_segmenter.py) identifies provisions. The [vector store](backend/app/services/vector_store_service.py) uses paragraph boundaries and falls back to recursive splitting for oversized paragraphs, with a 1,200-character target and 150-character overlap. Source offsets connect retrieval chunks to the original clause.
- **Retrieve by meaning and wording.** BGE embeds the question for dense search. BM25 ranks lexical matches such as amounts, defined terms and section numbers. The measured configuration requests up to 20 candidates per route.
- **Fuse and rerank.** Reciprocal Rank Fusion combines rank positions using `sum(1 / (60 + rank))`. A cross-encoder scores question–passage pairs. The top five passages supply evidence for generation.
- **Check citations.** The [RAG service](backend/app/services/rag_service.py) sends text to Groq and checks returned clause IDs and quotes against the retrieved evidence. Embeddings are used for search. The generator reads the selected text.

## Technology stack

| Component | Role in LegalDocAI |
|---|---|
| Streamlit | Upload, document selection, review screens and chat |
| FastAPI and Pydantic | HTTP endpoints, separate command and query handlers, structured inputs and model responses |
| PostgreSQL, SQLAlchemy and Alembic | Document metadata, ingestion state, clauses, analysis results and relational schema migrations |
| RustFS | S3-compatible object storage for original uploads |
| Kafka | Ingestion events consumed independently of the web request |
| Redis, Celery and Celery Beat | Task transport, background workers, periodic outbox dispatch and cache support |
| pypdf, PDFium, Pillow and Tesseract | Embedded text extraction, page rendering and OCR for scans |
| SentenceTransformers and ChromaDB | Local BGE embeddings and persistent vector search |
| BM25, RRF and cross-encoder | Keyword retrieval, rank fusion and final relevance ordering |
| Groq | Application inference for document analysis and grounded question answering |
| RAGAS and Ollama | Offline grading of saved answers and retrieved evidence |
| Docker Compose and pytest | Local service orchestration and regression tests |

## Quick start

Use Docker Compose, Python 3.13 and a Groq API key. Run commands from the repository root. The frontend runs on the host and the backend stack runs in Docker.

```bash
git clone https://github.com/animeshkarmakar7/Document-Verification-AI.git
cd Document-Verification-AI
```

Create `backend/.env` locally using [the example](backend/.env.example) as a reference. Keep real credentials out of Git. Set these values for the default Compose setup.

```dotenv
GROQ_API_KEY=replace_with_your_key
GROQ_MODEL=openai/gpt-oss-20b
```

```bash
docker compose --env-file backend/.env -f backend/docker-compose.yml up -d --build
docker compose -f backend/docker-compose.yml ps
curl http://localhost:8000/health
```

In a separate terminal, activate a Python virtual environment and start the UI.

```bash
python -m pip install streamlit requests
python -m streamlit run frontend/app.py
```

Open [Streamlit](http://localhost:8501) or explore the [FastAPI documentation](http://localhost:8000/docs). Upload a non-sensitive PDF, PNG or JPEG up to 10 MB. Allow time for model downloads on first use. Check that clauses appear, then ask a question with an answer you can verify in the source.

### API guide

All paths below use the `/api/v1` prefix. Replace `{id}` with the document ID returned by the upload.

| Method | Path | Purpose |
|---|---|---|
| POST | `/commands/documents/upload` | Submit a multipart upload |
| GET | `/queries/documents/{id}/pipeline-status` | Inspect ingestion progress |
| GET | `/queries/documents/{id}/clauses` | Read extracted clauses |
| GET | `/queries/documents/{id}/summary` | Request the overview |
| GET | `/queries/documents/{id}/risk-dashboard` | Inspect risk findings |
| POST | `/commands/documents/{id}/chat` | Ask a document-specific question |
| GET | `/queries/documents/{id}/chat-history` | Read the conversation |

## Evaluation

### Answer quality

The [development dataset](eval/golden_ragas.json) contains 50 questions across two PDFs. The completed RAGAS run used **45 answerable queries**. The five unanswerable cases were excluded and need a separate abstention test. The generated references still require human review.

The application generated answers with Groq `openai/gpt-oss-20b`. RAGAS 0.4.4 evaluated those saved answers and their original contexts with Ollama `llama3.2:3b`. Answer relevancy used `BAAI/bge-large-en-v1.5` embeddings. All 180 scores were recorded, including zeros.

| RAGAS metric | Mean | What it measures |
|---|---:|---|
| Context precision | **0.9618** | Whether relevant passages rank ahead of irrelevant passages |
| Context recall | **0.8059** | How much of the reference answer the retrieved passages support |
| Faithfulness | **0.8648** | How much of the generated answer the retrieved passages support |
| Answer relevancy | **0.6878** | How directly the answer addresses the question |

Answer relevancy was the lowest score. A useful next step is to inspect low-scoring answers for omitted conditions, indirect wording and judge errors. These are automated development measurements on a small corpus. They do not establish legal accuracy.

### Service latency

| Stage | p50 | p95 |
|---|---:|---:|
| Hybrid retrieval with reranking | 651 ms | 4.41 s |
| Full chat service, including retrieval | 8.68 s | 18.66 s |

The benchmark called the chat service against isolated SQLite and Chroma stores. It used BGE embeddings and `cross-encoder/ms-marco-MiniLM-L6-v2` reranking. The test laptop had a Ryzen 5 4600H, 16 GB RAM and a GTX 1650 Ti. The offline judge ran separately.

42 questions succeeded on the first service attempt. Three required later attempts, including one after a citation recovery change. The table uses nearest-rank percentiles across the 45 successful calls, including cold queries and retries within a call. It excludes failed attempts, waits between attempts, ingestion, browser traffic and judging. Treat these values as a resumed local benchmark rather than a production latency guarantee.

[Inspect the per-query measurements](docs/evaluation.csv). To verify the tables, average each score column and sort each latency column independently. The 23rd and 43rd observations give p50 and p95. The CSV excludes document text and model responses.

### Retrieval ablation

This separate [retrieval experiment](eval/results/golden_evaluation_report.md) compares ranking methods before the full chat path. Hit@5 and MRR@10 use 45 answerable questions. Timings cover all 50 questions.

| Method | Hit@5 | MRR@10 | p50 | p95 |
|---|---:|---:|---:|---:|
| Dense | 0.9556 | 0.9119 | 283.8 ms | 337.3 ms |
| BM25 | 0.8889 | 0.8624 | 7.2 ms | 9.7 ms |
| Hybrid RRF | 0.9556 | 0.8965 | 283.2 ms | 328.3 ms |

Dense and hybrid search tied on Hit@5. Dense ranked the first relevant result slightly higher on average. BM25 had the lowest latency.

### Ingestion experiments

| Experiment | Setup | Measured result |
|---|---|---|
| SHA-256 deduplication | 20 uploads, including 5 exact duplicates | Encoder invocations fell from 20 to 15, a **25% reduction** |
| Local page sharding | 50-page PDF, three runs per mode | One process averaged 72.151 s versus 95.174 s with four processes |

The [ingestion benchmark](eval/results/REPORT.md) measured a 31.91% slowdown with four local processes. It included extraction, chunking and indexing. Kafka and Celery dispatch were outside the timer.

**Next evaluation target — 100 queries.** Expand the reference set across more agreements, have reviewers check the source passages, and report answerable and unanswerable cases separately.

## Operations and deployment

The [Compose configuration](backend/docker-compose.yml) is for local development. The backend image runs Alembic migrations before starting Uvicorn. Review migrations and back up PostgreSQL before upgrading a persistent environment.

| Symptom | First checks |
|---|---|
| Upload remains queued | Check Kafka, the ingestion consumer, outbox publication and Celery Beat. |
| Processing stops after dispatch | Inspect the CPU worker logs, Redis connectivity and access to the source object. |
| Chat is slow | Separate model loading and retrieval time from Groq generation and rate-limit waits. |
| Evidence looks incomplete | Compare the original page, OCR text, clause boundaries and retrieved passages in that order. |

```bash
docker compose -f backend/docker-compose.yml logs --tail=100 ingestion-service celery-worker-cpu celery-beat
docker compose -f backend/docker-compose.yml logs --tail=100 backend kafka redis
```

The health endpoint checks API availability. Verify an upload through to a cited answer before declaring the full pipeline healthy. Avoid exposing document text or credentials when sharing logs.

### Development and tests

Install project dependencies with Poetry from the repository root. The focused tests below exercise the chat service and citation checks.

```bash
poetry install --with dev --no-root
poetry run python -m pytest backend/tests/test_rag_service.py -q
```

### Privacy and limitations

- Use synthetic or authorized documents. Groq receives selected document text for inference. Local grading does not make application inference local.
- Before a shared deployment, verify authentication and document ownership across uploads, search, chat, storage and retries. Replace development credentials, use TLS, restrict service access and define retention and deletion policies.
- Verify OCR quality, especially for scans, tables, dates and monetary amounts. A retrieval miss can hide an important exception.
- Risk scores prioritize manual review. LegalDocAI does not authenticate signatures or establish a contract’s validity. Consult a qualified professional for legal advice.

