import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.config.settings import settings
from app.repositories.ingestion_repository import IngestionRepository
from app.services.kafka_service import KafkaEventPublisher

logger = logging.getLogger(__name__)


class OutboxDispatcher:
    def __init__(
        self,
        publisher=None,
        min_age_seconds: int | None = None,
        max_attempts: int | None = None,
        backoff_base_seconds: int | None = None,
        backoff_max_seconds: int | None = None,
        batch_size: int | None = None,
    ) -> None:
        self.publisher = publisher or KafkaEventPublisher()
        self.min_age_seconds = (
            settings.OUTBOX_MIN_AGE_SECONDS if min_age_seconds is None else min_age_seconds
        )
        self.max_attempts = (
            settings.OUTBOX_MAX_ATTEMPTS if max_attempts is None else max_attempts
        )
        self.backoff_base_seconds = (
            settings.OUTBOX_BACKOFF_BASE_SECONDS
            if backoff_base_seconds is None else backoff_base_seconds
        )
        self.backoff_max_seconds = (
            settings.OUTBOX_BACKOFF_MAX_SECONDS
            if backoff_max_seconds is None else backoff_max_seconds
        )
        self.batch_size = settings.OUTBOX_BATCH_SIZE if batch_size is None else batch_size

    def dispatch_pending(self, db: Session, now: datetime | None = None) -> dict[str, int]:
        now = now or datetime.now(UTC)
        repo = IngestionRepository(db)
        events = repo.list_due_outbox_events(
            now=now,
            older_than=now - timedelta(seconds=self.min_age_seconds),
            limit=self.batch_size,
        )
        result = {"published": 0, "retried": 0, "dead": 0}

        for event in events:
            event.attempt_count += 1
            event.last_attempt_at = now
            try:
                self.publisher.publish(
                    topic=event.topic,
                    key=event.aggregate_id,
                    payload=event.payload,
                )
            except Exception as exc:
                event.error_message = str(exc)
                if event.attempt_count >= self.max_attempts:
                    event.status = "dead"
                    event.next_attempt_at = None
                    result["dead"] += 1
                    logger.error(
                        "Outbox event reached the maximum publish attempts",
                        extra={
                            "_event": "outbox_event_dead",
                            "_outbox_event_id": event.id,
                            "_attempt_count": event.attempt_count,
                            "_error": str(exc),
                        },
                    )
                else:
                    delay = min(
                        self.backoff_base_seconds * (2 ** (event.attempt_count - 1)),
                        self.backoff_max_seconds,
                    )
                    event.status = "pending"
                    event.next_attempt_at = now + timedelta(seconds=delay)
                    result["retried"] += 1
                    logger.warning(
                        "Outbox publish failed; event scheduled for retry",
                        extra={
                            "_event": "outbox_event_retry_scheduled",
                            "_outbox_event_id": event.id,
                            "_attempt_count": event.attempt_count,
                            "_retry_after_seconds": delay,
                            "_error": str(exc),
                        },
                    )
            else:
                repo.mark_outbox_published(event)
                result["published"] += 1

        if events:
            db.commit()
        return result
