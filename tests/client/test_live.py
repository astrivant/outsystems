"""
Exercise direct IIS order and adjustment receipts against an explicitly supplied disposable API.
"""

from __future__ import annotations

import asyncio
from uuid import uuid4

import pytest
from outsystems_client import AsyncClient, Client
from outsystems_client.traffic import generate, run, run_async


def test_live_api_inventory_and_replay(pytestconfig: pytest.Config) -> None:
    """
    Preserve baseline stock while proving reads, corrections, orders, rejection and replay.

    Args:
        pytestconfig (pytest.Config): Explicit opt-in for the disposable service fixture.

    Returns:
        None: The service returns durable receipts and ends at its original stock.
    """
    if not pytestconfig.getoption("live_api"):
        pytest.skip("Use --live-api only against a disposable fixture")
    with Client.from_env() as client:
        before = {row.id: row.stock for row in client.catalog(fresh=True)}["field"]
        assert client.wait(client.adjust_stock("field", 2)).stock == before + 2
        identity = uuid4()
        first = client.wait(client.order("field", request_id=identity))
        assert first.state == "complete" and first.stock == before + 1
        assert client.wait(client.order("field", request_id=identity)) == first
        refusal = client.wait(client.adjust_stock("field", -1000000))
        assert refusal.state == "rejected" and refusal.stock == before + 1
        assert client.wait(client.adjust_stock("field", -1)).stock == before
        assert client.receipt(first.work) == first
        cases = generate(["field"], 12, read_fraction=1)
        assert run(client, cases, concurrency=2).summary()["read"] == 12

    async def asynchronous_reads() -> None:
        """
        Reuse the same fixture for the event-loop-owned client adapter.

        Returns:
            None: Every generated read completes.
        """
        async with AsyncClient.from_env() as client:
            assert (await run_async(client, cases, concurrency=2)).summary()["read"] == 12

    asyncio.run(asynchronous_reads())
