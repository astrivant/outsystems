"""
Exercise actual SDK traffic through an owned local HTTP server and the measurement pipeline.
"""

from __future__ import annotations

import asyncio
import json
from http import HTTPStatus
from pathlib import Path
from threading import Event, Thread
from uuid import UUID

import httpx
import pytest
from outsystems.benchmark.metrics import Measurements
from outsystems.benchmark.models import Profile, RunReport, Stage, codec
from outsystems.benchmark.query import CapacityReader
from outsystems.benchmark.runtime import run, write_report
from outsystems.cache import DragonflyCache
from outsystems.models import AdjustmentReceipt, Order, StockAdjustment
from outsystems.service import ApiBuilder, Status
from werkzeug.serving import make_server

from tests.runtime.support import MemoryCache, MemoryPublisher, MemoryStore


@pytest.mark.parametrize("style", ["async", "threads"])
def test_real_http_measurements_cover_read_and_durable_write_paths(style: str, tmp_path: Path) -> None:
    """
    Validate telemetry plumbing with real sockets while keeping fixture SQL/broker behavior explicit.

    Args:
        style (str): Public client implementation under test.
        tmp_path (Path): Owned aggregate-report destination.

    Returns:
        None: All fixture work completes and real timing/header evidence reaches the report.
    """
    store = MemoryStore()

    class Publisher(MemoryPublisher):
        """
        Commit fixture work synchronously so receipt polling crosses the real HTTP boundary.
        """

        def publish(self, order: Order) -> None:
            """
            Retain one terminal synthetic adjustment under its original stable identity.

            Args:
                order (Order): SDK-submitted work parsed by the actual Flask routes.

            Returns:
                None: One fixture receipt becomes readable.
            """
            assert isinstance(order, StockAdjustment)
            store.receipts[order.request_id] = AdjustmentReceipt(order.request_id, order.item_id, True, 100, order.delta)

    status = Status()
    app = ApiBuilder(store, Publisher(), DragonflyCache(MemoryCache(), 2, status.traffic), status).build()
    server = make_server("127.0.0.1", 0, app, threaded=True)
    thread = Thread(target=server.serve_forever, name="load-contract-http")
    thread.start()
    profile = Profile(
        "http-fixture",
        "Do actual HTTP timings reach the measured graph?",
        "strong",
        ("http-boundary",),
        (Stage("measure", 16, 4, 0, 0.5),),
        max_p95_seconds=5.0,
    )
    metrics = Measurements(profile, 1, "static", 1, "fixture", "api", style)
    reader = CapacityReader("https://example.invalid", "fixture_capacity")
    reader.close()
    reader.client = httpx.Client(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                HTTPStatus.OK, json={"status": "success", "data": {"resultType": "vector", "result": [{"value": [1, "1"]}]}}
            )
        )
    )
    try:
        report = asyncio.run(
            run(
                profile,
                1,
                metrics,
                {"OUTSYSTEMS_BASE_URL": f"http://127.0.0.1:{server.server_port}", "OUTSYSTEMS_LOAD_ALLOW_WRITES": "true"},
                Event(),
                reader,
                style,
                42,
            )
        )
        result = report.stages[0]
        assert result.valid_scaling is True and result.slo_pass is True
        assert result.counts["read"] + result.counts["complete"] == 16
        assert store.receipts
        assert all(isinstance(key, UUID) for key in store.receipts)
        assert metrics.controllers == {"static"}
        destination = tmp_path / "reports" / "trial.json"
        write_report(destination, report)
        wire = json.loads(destination.read_text())
        assert wire["version"] == 1
        assert isinstance(wire["stages"], list)
        assert wire["stages"][0]["counts"]["read"] + wire["stages"][0]["counts"]["complete"] == 16
        assert codec.structure(wire, RunReport) == report
    finally:
        reader.close()
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
        assert not thread.is_alive()
