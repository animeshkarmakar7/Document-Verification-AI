# Runtime and repository search evidence

Read-only checks against the already-running Docker development stack.

## Container state
`docker ps` showed `legal-backend`, `legal-ingestion-service`, CPU Celery worker, Kafka, PostgreSQL, Redis, and RustFS up/healthy (app services up; dependencies healthy). The application image uses `/app/backend` as working directory and does not bind-mount source, so these checks reflect the running image.

## Production splitter dependency failure
Command: `docker exec legal-backend python -c "from langchain_text_splitters import RecursiveCharacterTextSplitter; RecursiveCharacterTextSplitter.from_tiktoken_encoder(chunk_size=900,chunk_overlap=120); print('page splitter ready')"`
Observed: `ImportError: Could not import tiktoken python package. This is needed in order to calculate max_tokens_for_prompt. Please install it with pip install tiktoken.`

`backend/Dockerfile` uses `poetry install --only main --no-interaction --no-ansi --no-root`; runtime image does not have this dependency installed. The call site is `backend/app/services/page_shard_processor.py:44-52`.

## Outbox / topic / cache searches
`rg -n "RedisCacheService|HIGH_RISK_KEYWORDS|MEDIUM_RISK_KEYWORDS|time_limit|soft_time_limit|outbox" backend/app`

The outbox matches were event creation and marking in `backend/app/cqrs/commands.py:107,123,136`, `backend/app/workers/kafka_ingestion_consumer.py:63,77`, `backend/app/repositories/ingestion_repository.py:54,59`, and model declaration. No polling/dispatch loop surfaced. RedisCacheService matches were its class definition only; no integration call site surfaced. Keyword constants occur only as declarations, with no usage matches beyond declaration. No Celery time-limit matches surfaced.

`backend/app/workers/kafka_ingestion_consumer.py:18-36` subscribes to the document-ingest topic. Within its handler (`:39-82`) page shard events are produced and Celery tasks are directly enqueued. No second consumer for the page-shard topic was found by repository search.

## Database sample (read-only)
`docker exec legal-postgres psql -U postgres -d legal_ai ...` returned 3 PDF records (2 `CLAUSES_SEGMENTED`, 1 `EXPLAINED`), 3 OCR rows, 145 clause rows, and 2 ingestion jobs. Two legal agreement PDFs had 10 and 3 pages; a separate one-page record was unrelated résumé/CV material and was excluded from sample text excerpts. Total legal fixture pages: 13.

## Test environment
`backend/app/config/settings.py:56-61` loads `backend/.env`. `backend/app/services/risk_evaluator.py:62` uses `api_key or settings.GROQ_API_KEY`, so `api_key=""` does not prevent use of a configured key. Two initial tests consequently reached Groq; exact output is preserved in `test_evidence.md`.
