from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    APP_NAME: str = "Legal Document Intelligence"
    APP_VERSION: str = "1.0.0"
    ENVIRONMENT: str = "development"

    DATABASE_HOST: str = "localhost"
    DATABASE_PORT: int = 5432
    DATABASE_NAME: str = "legal_ai"
    DATABASE_USER: str = "postgres"
    DATABASE_PASSWORD: str = "postgres"

    STORAGE_ENDPOINT: str = ""
    STORAGE_ACCESS_KEY: str = "legal_admin"
    STORAGE_SECRET_KEY: str = "change-this-password"
    STORAGE_BUCKET: str = "legal-documents"
    STORAGE_REGION: str = "us-east-1"
    LOCAL_STORAGE_DIR: str = "local_storage"
    PRESIGNED_UPLOAD_EXPIRY_SECONDS: int = 900
    API_BASE_URL: str = "http://localhost:8000"

    MAX_UPLOAD_SIZE_MB: int = 10
    LOG_LEVEL: str = "INFO"

    GROQ_API_KEY: str = ""
    GROQ_MODEL: str = "openai/gpt-oss-20b"
    LLM_CLASSIFICATION_BATCH_SIZE: int = 10
    GPU_WORKER_ENABLED: bool = False

    EMBEDDING_MODEL: str = "BAAI/bge-large-en-v1.5"
    EMBEDDING_QUERY_INSTRUCTION: str = "Represent this sentence for searching relevant passages:"
    RERANKER_MODEL: str = "cross-encoder/ms-marco-MiniLM-L6-v2"
    RERANKER_BATCH_SIZE: int = 16
    RETRIEVAL_CANDIDATE_K: int = 20
    RETRIEVAL_FINAL_K: int = 5
    RRF_K: int = 60
    VECTOR_STORE_DIRECTORY: str = str(BACKEND_DIR / ".chroma_db")

    DEDUP_CACHE_BACKEND: str = "memory"
    REDIS_URL: str = "redis://localhost:6379/0"
    CELERY_BROKER_URL: str = "redis://localhost:6379/1"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/2"
    KAFKA_BOOTSTRAP_SERVERS: str = "localhost:9092"
    KAFKA_DOCUMENT_INGEST_TOPIC: str = "doc.ingest.requested"
    KAFKA_DLQ_TOPIC: str = "pdf.page.shards.dlq"
    OUTBOX_MIN_AGE_SECONDS: int = 5
    OUTBOX_MAX_ATTEMPTS: int = 5
    OUTBOX_BACKOFF_BASE_SECONDS: int = 5
    OUTBOX_BACKOFF_MAX_SECONDS: int = 300
    OUTBOX_BATCH_SIZE: int = 100
    PDF_TEXT_PAGE_BATCH_SIZE: int = 25
    SCANNED_PDF_OCR_PAGE_BATCH_SIZE: int = 5
    PDF_SHARD_SIZE_PAGES: int = 50

    model_config = SettingsConfigDict(
        env_file=(
            BACKEND_DIR / ".env",
            ".env",
        ),
        extra="ignore",
    )


settings = Settings()
