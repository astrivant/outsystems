"""
Run the client against the actual Flask routes and strict broker envelopes.
"""

from __future__ import annotations

import json
from http import HTTPStatus
from uuid import uuid4

import httpx
import pytest
from outsystems.cache import DragonflyCache
from outsystems.collector import parse_record
from outsystems.models import AdjustmentReceipt, Receipt, StockAdjustment, codec
from outsystems.service import ApiBuilder, Status
from outsystems_client import Client, WorkRequest

from tests.runtime.support import MemoryCache, MemoryPublisher, MemoryStore


def test_sdk_adjustment_admission_and_primary_receipt() -> None:
    """
    Traverse the packaged client, actual HTTP routes, Kafka parser and durable receipt shape.

    Returns:
        None: Corrections remain queued until an authoritative result appears.
    """
    store, publisher = MemoryStore(), MemoryPublisher()
    app = ApiBuilder(store, publisher, DragonflyCache(MemoryCache(), 2), Status()).build()
    config = "http://fixture.example.test"
    with Client(config, transport=httpx.WSGITransport(app=app)) as client:
        work = WorkRequest("field", delta=10)
        accepted = client.submit(work)
        assert accepted.state == "queued" and accepted.stock is None
        assert client.receipt(work).state == "queued"
        queued = publisher.orders[0]
        assert isinstance(queued, StockAdjustment) and queued.delta == 10
        assert parse_record(json.dumps(queued.wire()).encode(), str(work.request_id).encode()) == queued
        store.receipts[work.request_id] = AdjustmentReceipt(work.request_id, "field", True, 15, 10)
        assert client.wait(accepted, interval=0.001).stock == 15
        assert client.catalog(fresh=True)[0].id == "airwave"


@pytest.mark.parametrize("delta", [True, 0, 1000001, -1000001, "1", 0.5])
def test_adjustment_api_rejects_invalid_input(delta: object) -> None:
    """
    Enforce signed integer bounds before broker admission.

    Args:
        delta (object): Invalid external correction.

    Returns:
        None: The server rejects the envelope and publishes zero records.
    """
    publisher = MemoryPublisher()
    app = ApiBuilder(MemoryStore(), publisher, DragonflyCache(MemoryCache(), 2), Status()).build()
    with app.test_client() as client:
        result = client.post("/demo/write/inventory-adjustments", json={"requestId": str(uuid4()), "itemId": "field", "delta": delta})
        assert result.status_code == HTTPStatus.BAD_REQUEST
    assert publisher.orders == []


def test_sql_receipt_boolean_stays_separate_from_stock_integer() -> None:
    """
    Preserve exact boolean decisions after cattrs receives its strict integer hook.

    Returns:
        None: Both decision values decode while integer and string substitutes fail.
    """
    from cattrs.errors import ClassValidationError

    identity = uuid4()
    for flag in (True, False):
        data = {"request_id": str(identity), "item_id": "field", "accepted": flag, "stock": 5}
        assert codec.structure(data, Receipt).accepted is flag
        assert codec.structure({**data, "delta": -1}, AdjustmentReceipt).accepted is flag
    for invalid in (1, 0, "true"):
        with pytest.raises(ClassValidationError):
            codec.structure({"request_id": str(identity), "item_id": "field", "accepted": invalid, "stock": 5}, Receipt)
