from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database.base import Base
from app.models.ingestion import OutboxEvent


def _session_factory(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'outbox-test.db'}")
    Base.metadata.create_all(engine, tables=[OutboxEvent.__table__])
    return sessionmaker(bind=engine)


def test_committed_outbox_event_is_retried_then_published_once(tmp_path):
    from app.services.outbox_dispatcher import OutboxDispatcher

    sessions = _session_factory(tmp_path)
    old = datetime.now(UTC) - timedelta(minutes=1)
    with sessions() as db:
        event = OutboxEvent(
            topic="doc.ingest.requested", aggregate_id="doc-1",
            event_type="DocumentIngestRequested", payload={"document_id": "doc-1"},
            status="pending", created_at=old,
        )
        db.add(event)
        db.commit()
        event_id = event.id

    publisher = MagicMock()
    publisher.publish.side_effect = [RuntimeError("broker unavailable"), None]
    dispatcher = OutboxDispatcher(
        publisher=publisher, min_age_seconds=0, max_attempts=3,
        backoff_base_seconds=1, backoff_max_seconds=4,
    )
    first_now = datetime.now(UTC)
    with sessions() as db:
        first = dispatcher.dispatch_pending(db, now=first_now)
    assert first == {"published": 0, "retried": 1, "dead": 0}

    with sessions() as db:
        event = db.get(OutboxEvent, event_id)
        due_now = event.next_attempt_at + timedelta(seconds=1)
    with sessions() as db:
        second = dispatcher.dispatch_pending(db, now=due_now)
    assert second == {"published": 1, "retried": 0, "dead": 0}
    with sessions() as db:
        saved = db.get(OutboxEvent, event_id)
        assert saved.status == "published"
        assert saved.attempt_count == 2
        assert saved.published_at is not None
    assert publisher.publish.call_count == 2


def test_permanently_failing_outbox_event_becomes_dead(tmp_path):
    from unittest.mock import MagicMock

    from app.services.outbox_dispatcher import OutboxDispatcher

    sessions = _session_factory(tmp_path)
    with sessions() as db:
        event = OutboxEvent(
            topic="doc.ingest.requested", aggregate_id="doc-2",
            event_type="DocumentIngestRequested", payload={"document_id": "doc-2"},
            status="pending", created_at=datetime.now(UTC) - timedelta(minutes=1),
        )
        db.add(event)
        db.commit()
        event_id = event.id

    publisher = MagicMock()
    publisher.publish.side_effect = RuntimeError("permanent broker failure")
    dispatcher = OutboxDispatcher(
        publisher=publisher, min_age_seconds=0, max_attempts=3,
        backoff_base_seconds=1, backoff_max_seconds=4,
    )
    now = datetime.now(UTC)
    for _ in range(3):
        with sessions() as db:
            result = dispatcher.dispatch_pending(db, now=now)
        now += timedelta(seconds=10)
    assert result == {"published": 0, "retried": 0, "dead": 1}

    with sessions() as db:
        saved = db.get(OutboxEvent, event_id)
        assert saved.status == "dead"
        assert saved.attempt_count == 3
        assert saved.error_message == "permanent broker failure"
    with sessions() as db:
        final = dispatcher.dispatch_pending(db, now=now)
    assert final == {"published": 0, "retried": 0, "dead": 0}
    assert publisher.publish.call_count == 3


def test_outbox_dispatcher_is_scheduled_by_celery_beat():
    from app.workers.celery_app import celery_app

    schedule = celery_app.conf.beat_schedule["dispatch-pending-outbox-events"]
    assert schedule["task"] == "ingestion.dispatch_pending_outbox"
    assert schedule["schedule"] == 15.0
