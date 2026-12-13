"""
Verify atomic adjustment and order replay against a real SQL Server through the packaged client.
"""

from __future__ import annotations

import secrets
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from outsystems.cache import DragonflyCache
from outsystems.configuration import Settings
from outsystems.database import SqlStore
from outsystems.exceptions import ConflictingWork
from outsystems.models import Order, StockAdjustment
from outsystems.service import ApiBuilder, Status
from outsystems_client import Client, WorkRequest

from tests.runtime.support import MemoryCache
from tests.sql_fixture import instance


def test_atomic_inventory_and_client_receipts(tmp_path: Path, pytestconfig: pytest.Config) -> None:
    """
    Prove stock effects, replay conflicts and rejections using the canonical SQL resources.

    Args:
        tmp_path (Path): Isolated Docker mount directory.
        pytestconfig (pytest.Config): Explicit native acceptance opt-in.

    Returns:
        None: Replays apply once and the client receives authoritative terminal outcomes.
    """
    if not pytestconfig.getoption("native_sql"):
        pytest.skip("Use --native-sql on a Docker host with Linux/amd64 SQL support")
    with instance(tmp_path / "spool") as fixture:
        settings = Settings(fixture.server, fixture.password, "sa", "fixture.example.test", trust_sql_certificate=True)
        store = SqlStore(settings)
        store.bootstrap({"SQL_READ_PASSWORD": "Aa9!" + secrets.token_urlsafe(32), "SQL_WRITE_PASSWORD": "Aa9!" + secrets.token_urlsafe(32)})
        work = StockAdjustment(uuid4(), "field", 10)
        with ThreadPoolExecutor(max_workers=4) as executor:
            results = list(executor.map(store.adjust, [work] * 4))
        assert all(row.accepted and row.stock == 15 for row in results)
        assert {row.id: row.stock for row in store.catalog()}["field"] == 15
        with pytest.raises(ConflictingWork):
            store.adjust(StockAdjustment(work.request_id, "field", 9))
        rejected = StockAdjustment(uuid4(), "field", -100)
        assert store.adjust(rejected).accepted is False
        order = Order(uuid4(), "field")
        assert store.apply(order).stock == 14
        assert store.apply(order).stock == 14
        # A later stock change preserves the earlier rejection's commit-time quantity on replay.
        assert store.adjust(rejected).stock == 15

        class ImmediatePublisher:
            """
            Apply acknowledged work synchronously to isolate HTTP and SQL from broker deployment.
            """

            def publish(self, order: Order) -> None:
                """
                Execute the real SQL effect before returning fixture admission.

                Args:
                    order (Order): Original order or correction.

                Returns:
                    None: A durable receipt exists.
                """
                if isinstance(order, StockAdjustment):
                    store.adjust(order)
                else:
                    store.apply(order)

            def ping(self) -> None:
                """
                Reuse the real database availability boundary.

                Returns:
                    None: SQL is reachable.
                """
                store.ping()

        app = ApiBuilder(store, ImmediatePublisher(), DragonflyCache(MemoryCache(), 2), Status()).build()
        with Client("http://fixture.example.test", transport=httpx.WSGITransport(app=app)) as client:
            assert client.wait(client.adjust_stock("field", 6), interval=0.001).stock == 20
            assert client.wait(client.order("field"), interval=0.001).stock == 19
            refusal = client.wait(client.adjust_stock("field", -100), interval=0.001)
            assert refusal.state == "rejected" and refusal.stock == 19
            replay = WorkRequest("field", refusal.work.request_id, -100)
            assert client.receipt(replay) == refusal
        # Read-tier SQL credentials receive receipt access while stock writes remain denied.
        with closing(fixture.connect("outsystems")) as connection:
            cursor = connection.cursor()
            cursor.execute("EXECUTE AS USER = 'relay_read'")
            try:
                cursor.execute("SELECT HAS_PERMS_BY_NAME('dbo.Inventory', 'OBJECT', 'UPDATE')")
                row = cursor.fetchone()
                assert row is not None and row[0] == 0
            finally:
                # Restore the login context before the native driver resets and closes its pooled session.
                cursor.execute("REVERT")
