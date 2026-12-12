from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock

from app.workers import kafka_ingestion_consumer as consumer


def test_document_ingest_redelivery_enqueues_each_shard_once(monkeypatch):
    db = MagicMock()
    job = SimpleNamespace(
        id="job-1", document_id="doc-1", object_key="contracts/doc-1.pdf",
        processing_pool="cpu",
    )
    shard = SimpleNamespace(
        document_id="doc-1", shard_index=0, dispatched_at=None,
        page_start=1, page_end=5,
    )
    repo = MagicMock()
    repo.get_job_by_document_id.return_value = job
    repo.mark_shard_dispatched.side_effect = lambda item: setattr(
        item, "dispatched_at", datetime.now(UTC)
    )
    plan = SimpleNamespace(page_count=5, shards=[shard])
    monkeypatch.setattr(consumer, "SessionLocal", lambda: db)
    monkeypatch.setattr(consumer, "IngestionRepository", lambda _db: repo)
    monkeypatch.setattr(
        consumer.PdfShardingService, "create_shard_plan", lambda *_a, **_kw: plan
    )
    enqueue = MagicMock()
    monkeypatch.setattr(consumer.process_page_shard, "apply_async", enqueue)

    payload = {"document_id": "doc-1", "object_key": "contracts/doc-1.pdf"}
    consumer.handle_document_ingest_requested(payload)
    consumer.handle_document_ingest_requested(payload)

    enqueue.assert_called_once_with(
        args=["doc-1", 0], queue="cpu", task_id="page-shard-doc-1-0"
    )
    repo.mark_shard_dispatched.assert_called_once_with(shard)
