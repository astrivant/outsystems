"""
Check admission acknowledgement, completion visibility, role errors and cache failure behavior.
"""

from __future__ import annotations

import json
from http import HTTPStatus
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
        assert accepted.status_code == HTTPStatus.ACCEPTED
        assert publisher.orders == [parse_order(ORDER)]
        assert store.receipt_reads == 0
        assert client.get("/readyz").status_code == HTTPStatus.OK
        assert client.get("/readyz/read").status_code == HTTPStatus.SERVICE_UNAVAILABLE
        store.available = True
        assert client.get("/demo/read/orders/" + IDENTITY).status_code == HTTPStatus.ACCEPTED
        store.receipts[UUID(IDENTITY)] = Receipt(UUID(IDENTITY), "airwave", True, 11)
        finished = client.get("/demo/read/orders/" + IDENTITY + "?itemId=airwave")
        assert finished.status_code == HTTPStatus.OK
        assert finished.json == {**ORDER, "state": "complete", "stock": 11}
        assert client.get("/demo/read/orders/" + IDENTITY + "?itemId=link").status_code == HTTPStatus.CONFLICT
        status.stop.set()
        assert client.post("/demo/write/orders", json=ORDER).status_code == HTTPStatus.SERVICE_UNAVAILABLE
        assert client.get("/healthz").status_code == HTTPStatus.OK
        assert IDENTITY.encode() not in client.get("/metrics").data


def test_failed_broker_acknowledgement_never_returns_acceptance() -> None:
    """
    Reject uncertain broker delivery while retaining malformed-input and size boundaries.

    Returns:
        None: Broker failure receives 503 and invalid envelopes remain rejected.
    """
    store, publisher = MemoryStore(), MemoryPublisher(available=False)
    with ApiBuilder(store, publisher, DragonflyCache(MemoryCache(), 2), Status()).build().test_client() as client:
        assert client.post("/demo/write/orders", json=ORDER).status_code == HTTPStatus.SERVICE_UNAVAILABLE
        assert publisher.orders == []
        assert client.post("/demo/write/orders", json={**ORDER, "extra": "invalid"}).status_code == HTTPStatus.BAD_REQUEST
        assert client.post("/demo/write/orders", data="x" * 8193).status_code == HTTPStatus.CONTENT_TOO_LARGE
        assert client.get("/demo/read/orders/invalid").status_code == HTTPStatus.BAD_REQUEST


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


@pytest.mark.parametrize(
    "path,body",
    [
        ("/demo/write/orders", ORDER),
        ("/demo/write/inventory-adjustments", {**ORDER, "delta": 1}),
    ],
)
def test_write_work_accounting_spans_broker_wait_and_releases_after_failures(
    monkeypatch: pytest.MonkeyPatch, path: str, body: dict[str, str | int]
) -> None:
    """
    Observe admitted writes while their broker acknowledgement is blocked.

    Args:
        monkeypatch (pytest.MonkeyPatch): Replace the broker boundary with explicit events.
        path (str): Public order or stock-adjustment endpoint.
        body (dict[str, str | int]): Valid immutable work envelope.

    Returns:
        None: Active writes appear once, operational reads stay separate and every outcome releases its count.
    """
    from threading import Event, Thread

    from outsystems.exceptions import DependencyUnavailable
    from outsystems.models import Order

    entered, release = Event(), Event()
    status = Status(queue_depth=lambda: 3)
    publisher = MemoryPublisher()

    def publish(selected: MemoryPublisher, order: Order) -> None:
        """
        Hold the broker boundary until its owned work is observed.

        Args:
            selected (MemoryPublisher): Test-selected broker availability.
            order (Order): Submitted work retained only in fixture memory.

        Returns:
            None: The explicit release permits acknowledgement.

        Raises:
            DependencyUnavailable: The fixture selected broker failure.
        """
        selected.ping()
        entered.set()
        if not release.wait(5):
            raise DependencyUnavailable("Synthetic broker acknowledgement deadline")
        selected.orders.append(order)

    monkeypatch.setattr(MemoryPublisher, "publish", publish)
    app = ApiBuilder(MemoryStore(), publisher, DragonflyCache(MemoryCache(), 2), status).build()
    responses: list[int] = []

    def submit() -> None:
        """
        Submit through a thread-owned Flask test client.

        Returns:
            None: The response status is retained for the owning test.
        """
        with app.test_client() as client:
            responses.append(client.post(path, json=body).status_code)

    worker = Thread(target=submit)
    worker.start()
    try:
        assert entered.wait(2)
        with app.test_client() as client:
            snapshot = client.get("/status").json
            assert isinstance(snapshot, dict)
            assert snapshot["inflight"] == 1
            assert snapshot["queued"] == 3
            metrics = client.get("/metrics").data
            assert b"outsystems_inflight 1.0" in metrics
            assert b"outsystems_http_queued 3.0" in metrics
    finally:
        release.set()
        worker.join(2)
    assert not worker.is_alive()
    assert responses == [HTTPStatus.ACCEPTED]
    with app.test_client() as client:
        snapshot = client.get("/status").json
        assert isinstance(snapshot, dict) and snapshot["inflight"] == 0
        publisher.available = False
        assert client.post(path, json=body).status_code == HTTPStatus.SERVICE_UNAVAILABLE
        snapshot = client.get("/status").json
        assert isinstance(snapshot, dict) and snapshot["inflight"] == 0
        assert client.post(path, json={}).status_code == HTTPStatus.BAD_REQUEST
        snapshot = client.get("/status").json
        assert isinstance(snapshot, dict) and snapshot["inflight"] == 0


def test_failed_dependency_probe_withdraws_the_previous_readiness_snapshot() -> None:
    """
    Preserve current readiness evidence after a previously healthy broker fails.

    Returns:
        None: The failed probe returns unavailable and clears the stale local readiness flag.
    """
    publisher, status = MemoryPublisher(), Status()
    app = ApiBuilder(MemoryStore(), publisher, DragonflyCache(MemoryCache(), 2), status).build()
    with app.test_client() as client:
        assert client.get("/readyz").status_code == HTTPStatus.OK
        snapshot = client.get("/status").json
        assert isinstance(snapshot, dict) and snapshot["ready"] is True
        publisher.available = False
        assert client.get("/readyz").status_code == HTTPStatus.SERVICE_UNAVAILABLE
        snapshot = client.get("/status").json
        assert isinstance(snapshot, dict) and snapshot["ready"] is False


def test_nested_operational_request_preserves_parent_work_and_timing(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Keep nested Flask requests independent while they share an application context.

    Args:
        monkeypatch (pytest.MonkeyPatch): Test-scoped SQL fixture behavior owner.

    Returns:
        None: Child teardown retains the parent's active work and excludes operational timing headers.
    """
    status = Status()
    app = ApiBuilder(MemoryStore(), MemoryPublisher(), DragonflyCache(MemoryCache(), 2), status).build()

    def catalog(store: MemoryStore) -> list[Inventory]:
        """
        Inspect a nested status request while the actual catalog unit remains active.

        Args:
            store (MemoryStore): Parent SQL fixture.

        Returns:
            list[Inventory]: The synthetic inventory retained by the parent unit.
        """
        del store
        assert status.snapshot()["inflight"] == 1
        with app.test_client() as nested:
            response = nested.get("/status")
            assert response.status_code == HTTPStatus.OK
            assert "Server-Timing" not in response.headers
        assert status.snapshot()["inflight"] == 1
        return [Inventory("airwave", 12)]

    monkeypatch.setattr(MemoryStore, "catalog", catalog)
    with app.test_client() as client:
        response = client.get("/demo/read/items?fresh=true")
        assert response.status_code == HTTPStatus.OK
        assert "sql-write;dur=" in response.headers["Server-Timing"]
    assert status.snapshot()["inflight"] == 0
