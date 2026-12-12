import sys
from types import ModuleType
from unittest.mock import MagicMock

from app.services.kafka_service import _build_producer


def test_build_producer_supports_kafka_python_without_no_brokers_available(monkeypatch):
    fake_kafka = ModuleType("kafka")
    fake_errors = ModuleType("kafka.errors")
    producer = MagicMock()
    fake_kafka.KafkaProducer = MagicMock(return_value=producer)
    monkeypatch.setitem(sys.modules, "kafka", fake_kafka)
    monkeypatch.setitem(sys.modules, "kafka.errors", fake_errors)

    assert _build_producer() is producer
    fake_kafka.KafkaProducer.assert_called_once()
