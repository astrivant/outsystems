"""
Check admission acknowledgement, completion visibility, role errors and cache failure behavior.
"""

from __future__ import annotations

import json
from uuid import UUID

import pytest
from outsystems.cache import DragonflyCache
from outsystems.collector import parse_record
from outsystems.configuration import Settings
from outsystems.exceptions import InvalidWork
from outsystems.models import Inventory, Receipt, parse_order
from outsystems.service import ApiBuilder, Status

from tests.runtime.support import MemoryCache, MemoryPublisher, MemoryStore

IDENTITY = "8dd3130d-e6cf-488b-98e6-b4e65420ef34"
ORDER = {"requestId": IDENTITY, "itemId": "airwave"}


def test_kafka_admission_survives_sql_failure_and_receipts_bypass_cache() -> None:
    """
    Preserve queued admission during SQL failure and expose the subsequent durable outcome.

    Returns:
        None: Kafka acceptance and SQL completion have distinct HTTP outcomes.
    """
    store, publisher, status = MemoryStore(available=False), MemoryPublisher(), Status()
    app = ApiBuilder(store, publisher, DragonflyCache(MemoryCache(), 2), status).build()
    with app.test_client() as client:
        accepted = client.post("/demo/write/orders", json=ORDER)
        assert accepted.status_code == 202
        assert publisher.orders == [parse_order(ORDER)]
        assert store.receipt_reads == 0
        assert client.get("/readyz").status_code == 200
        assert client.get("/readyz/read").status_code == 503
        store.available = True
        assert client.get("/demo/read/orders/" + IDENTITY).status_code == 202
        store.receipts[UUID(IDENTITY)] = Receipt(UUID(IDENTITY), "airwave", True, 11)
        finished = client.get("/demo/read/orders/" + IDENTITY + "?itemId=airwave")
        assert finished.status_code == 200
        assert finished.json == {**ORDER, "state": "complete", "stock": 11}
        assert client.get("/demo/read/orders/" + IDENTITY + "?itemId=link").status_code == 409
        status.stop.set()
        assert client.post("/demo/write/orders", json=ORDER).status_code == 503
        assert client.get("/healthz").status_code == 200
        assert IDENTITY.encode() not in client.get("/metrics").data


def test_failed_broker_acknowledgement_never_returns_acceptance() -> None:
    """
    Reject uncertain broker delivery while retaining malformed-input and size boundaries.

    Returns:
        None: Broker failure receives 503 and invalid envelopes remain rejected.
    """
    store, publisher = MemoryStore(), MemoryPublisher(available=False)
    with ApiBuilder(store, publisher, DragonflyCache(MemoryCache(), 2), Status()).build().test_client() as client:
        assert client.post("/demo/write/orders", json=ORDER).status_code == 503
        assert publisher.orders == []
        assert client.post("/demo/write/orders", json={**ORDER, "extra": "invalid"}).status_code == 400
        assert client.post("/demo/write/orders", data="x" * 8193).status_code == 413
        assert client.get("/demo/read/orders/invalid").status_code == 400


def test_cache_fill_started_before_invalidation_stays_in_its_old_generation() -> None:
    """
    Exercise the stale-fill race through actual adapter operations and an intervening invalidation.

    Returns:
        None: A later read selects the new generation and its SQL result.
    """
    memory = MemoryCache()
    cache = DragonflyCache(memory, 2)

    def old_read() -> list[Inventory]:
        """
        Finish a read whose generation precedes a committed write.

        Returns:
            list[Inventory]: Earlier inventory snapshot.
        """
        cache.invalidate()
        return [Inventory("airwave", 12)]

    assert cache.catalog(old_read)[0].stock == 12
    assert cache.catalog(lambda: [Inventory("airwave", 11)])[0].stock == 11
    assert set(memory.expires.values()) == {2}
    memory.available = False
    assert cache.catalog(lambda: [Inventory("airwave", 10)])[0].stock == 10


@pytest.mark.parametrize("body,key", [(b"{}", b"id"), (b"x" * 8193, b"id"), (json.dumps(ORDER).encode(), b"wrong")])
def test_invalid_kafka_envelopes_fail_before_sql(body: bytes, key: bytes) -> None:
    """
    Preserve decoding and stable-partition identity boundaries.

    Args:
        body (bytes): Invalid or miskeyed envelope.
        key (bytes): Kafka partition key.

    Returns:
        None: Invalid work fails before any SQL operation.
    """
    with pytest.raises(InvalidWork):
        parse_record(body, key)


def test_configuration_redacts_secrets_and_quotes_odbc_values() -> None:
    """
    Preserve secret confinement and treat punctuation as part of a connection value.

    Returns:
        None: Representations redact credentials and ODBC braces remain escaped.
    """
    settings = Settings.read(
        {
            "SQL_SERVER": "localhost,1433",
            "SQL_PASSWORD": "synthetic};value",
            "KAFKA_BOOTSTRAP_SERVERS": "localhost:9092",
            "KAFKA_SECURITY_PROTOCOL": "PLAINTEXT",
        },
        "api",
    )
    assert "synthetic" not in repr(settings)
    assert "PWD={synthetic}};value}" in settings.sql()
    assert settings.threads == 2
