"""
Verify public-client observations, body limits and server evidence across both transports.
"""

from __future__ import annotations

import asyncio
from http import HTTPStatus

import httpx
import pytest
from outsystems.benchmark.metrics import Measurements
from outsystems.benchmark.models import Profile, Stage
from outsystems_client import AsyncClient, Client, Configuration
from outsystems_client.exceptions import ProtocolError
from outsystems_client.observations import HttpSample
from prometheus_client import generate_latest


@pytest.mark.parametrize("style", ["async", "threads"])
def test_all_http_attempts_retain_timing_and_controller_evidence(style: str) -> None:
    """
    Observe retry responses and successful bounded bodies using the same SDK contract.

    Args:
        style (str): Synchronous or asynchronous client.

    Returns:
        None: Both attempts retain their own outcomes and supported server observations.
    """
    samples: list[HttpSample] = []
    calls: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        """
        Return an explicit throttle followed by a valid catalog.

        Args:
            request (httpx.Request): SDK-owned fixture request.

        Returns:
            httpx.Response: Bounded public protocol response.
        """
        calls.append(request.method)
        return httpx.Response(
            HTTPStatus.TOO_MANY_REQUESTS if len(calls) == 1 else HTTPStatus.OK,
            json=[] if len(calls) == 1 else [{"id": "item", "stock": 1}],
            headers={
                "Retry-After": "0",
                "Server-Timing": "iis-read;dur=10,sql-write;dur=5",
                "X-Outsystems-Controller": "pid",
                "X-Outsystems-Sql-Budget": "2:4:8",
            },
        )

    config = Configuration("https://example.invalid", backoff=0, attempts=2)
    if style == "threads":
        with Client(config, transport=httpx.MockTransport(handle), observe=samples.append) as client:
            assert client.catalog()[0].stock == 1
    else:

        async def call() -> None:
            """
            Own the asynchronous fixture pool through completion.

            Returns:
                None: One catalog request completes after a throttle.
            """
            async with AsyncClient(config, transport=httpx.MockTransport(handle), observe=samples.append) as client:
                assert (await client.catalog())[0].stock == 1

        asyncio.run(call())
    assert [s.status for s in samples] == [HTTPStatus.TOO_MANY_REQUESTS, HTTPStatus.OK]
    assert all(s.controller == "pid" and s.seconds >= 0 for s in samples)
    profile = Profile("test", "What did the bounded fixture observe?", "strong", ("retry",), (Stage("measure", 1, 1, 0, 1.0),))
    metrics = Measurements(profile, 1, "pid", 1, "fixture", "gateway")
    for sample in samples:
        metrics.observe(sample)
    raw = generate_latest(metrics.registry).decode()
    assert 'observer="client-http"' in raw and 'observer="server-header"' in raw
    assert 'target="sql-write"' in raw and metrics.controllers == {"pid"}
    assert metrics.budget_violations == 0
    assert "example.invalid" not in raw and "Server-Timing" not in raw


def test_observations_preserve_body_admission_bounds() -> None:
    """
    Keep a telemetry callback from bypassing the SDK response-byte ceiling.

    Returns:
        None: Oversized responses fail while preserving a payload-free attempt sample.
    """
    samples: list[HttpSample] = []
    with Client(
        Configuration("https://example.invalid", response_bytes=8),
        transport=httpx.MockTransport(lambda _: httpx.Response(HTTPStatus.OK, content=b"x" * 20)),
        observe=samples.append,
    ) as client:
        with pytest.raises(ProtocolError):
            client.catalog()
    assert len(samples) == 1 and samples[0].status == HTTPStatus.OK
