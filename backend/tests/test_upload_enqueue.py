from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, Mock

import pytest
from app.cqrs.commands import DocumentCommandHandler
from app.models.enums import DocumentStatus


@pytest.mark.anyio
async def test_queued_document_without_job_is_enqueued(monkeypatch):
    document = SimpleNamespace(
        id="doc-queued-without-job",
        status=DocumentStatus.QUEUED,
        error_message=None,
        extension=".pdf",
    )
    upload = MagicMock()
    upload.upload = AsyncMock(return_value=document)
    ingestion_repo = MagicMock()
    ingestion_repo.get_job_by_document_id.return_value = None
    monkeypatch.setattr("app.cqrs.commands.UploadService", lambda db: upload)
    monkeypatch.setattr("app.cqrs.commands.IngestionRepository", lambda db: ingestion_repo)

    handler = DocumentCommandHandler(db=MagicMock())
    handler.enqueue_ingestion = Mock()

    result = await handler.upload_via_api(MagicMock())

    assert result is document
    handler.enqueue_ingestion.assert_called_once_with(
        document=document,
        processing_pool="cpu",
    )


@pytest.mark.anyio
async def test_queued_duplicate_with_active_job_is_not_enqueued_again(monkeypatch):
    document = SimpleNamespace(
        id="doc-already-queued",
        status=DocumentStatus.QUEUED,
        error_message=None,
        extension=".pdf",
    )
    upload = MagicMock()
    upload.upload = AsyncMock(return_value=document)
    ingestion_repo = MagicMock()
    ingestion_repo.get_job_by_document_id.return_value = SimpleNamespace(status="queued")
    monkeypatch.setattr("app.cqrs.commands.UploadService", lambda db: upload)
    monkeypatch.setattr("app.cqrs.commands.IngestionRepository", lambda db: ingestion_repo)

    handler = DocumentCommandHandler(db=MagicMock())
    handler.enqueue_ingestion = Mock()

    await handler.upload_via_api(MagicMock())

    handler.enqueue_ingestion.assert_not_called()


def test_images_use_cpu_queue_when_gpu_worker_is_disabled(monkeypatch):
    handler = DocumentCommandHandler(db=MagicMock())
    monkeypatch.setattr("app.cqrs.commands.settings.GPU_WORKER_ENABLED", False)

    assert handler._default_processing_pool(".png") == "cpu"


def test_images_can_use_gpu_queue_when_gpu_worker_is_enabled(monkeypatch):
    handler = DocumentCommandHandler(db=MagicMock())
    monkeypatch.setattr("app.cqrs.commands.settings.GPU_WORKER_ENABLED", True)

    assert handler._default_processing_pool(".png") == "gpu"
