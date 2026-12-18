"""
Exercise pooled API calls through replay, malformed responses, rejection and cancellation boundaries.
"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from http import HTTPStatus
from uuid import UUID, uuid4

import httpx
import pytest
from attrs import evolve
from hypothesis import given
from hypothesis import strategies as st
from outsystems_client import AsyncClient, Client, Configuration, Outcome, WorkRequest
from outsystems_client.exceptions import ClientError, CompletionTimeout, ProtocolError, TransportError
from outsystems_client.models import parse_catalog, parse_outcome
from outsystems_client.protocol import retry_delay
from outsystems_client.traffic import Case, generate, run, run_async

CONFIG = Configuration("https://gateway.example.test", backoff=0, max_backoff=0)


def response(work: WorkRequest, state: str = "complete", stock: int = 5) -> dict[str, str | int]:
    """
    Build a synthetic receipt that retains the submitted identity.

    Args:
        work (WorkRequest): Original immutable request.
        state (str): Queued or terminal business outcome.
        stock (int): Commit-time quantity.

    Returns:
        dict[str, str | int]: Public API receipt.
    """
    return {**work.wire(), "state": state, "stock": stock}


def test_retries_preserve_identity_payload_and_tier() -> None:
    """
    Keep one write identity across transport failure, pressure and eventual completion.

    Returns:
        None: Every attempt used the same original body on the configured write tier.
    """
    work = WorkRequest("airwave", delta=12)
    seen: list[bytes] = []

    def handler(request: httpx.Request) -> httpx.Response:
        """
        Inject two distinct transient failures before success.

        Args:
            request (httpx.Request): SDK-owned transport request.

        Returns:
            httpx.Response: Pressure or a durable receipt.

        Raises:
            httpx.ReadTimeout: The first attempt has uncertain delivery.
        """
        assert str(request.url) == "https://write.example.test/prefix/demo/write/inventory-adjustments"
        seen.append(request.content)
        if len(seen) == 1:
            raise httpx.ReadTimeout("Synthetic transient failure")
        return httpx.Response(HTTPStatus.SERVICE_UNAVAILABLE if len(seen) == 2 else HTTPStatus.OK, json=response(work))

    with Client(evolve(CONFIG, write_url="https://write.example.test/prefix"), transport=httpx.MockTransport(handler)) as client:
        assert client.submit(work) == Outcome(work, "complete", 5)
    assert len(seen) == 3 and len(set(seen)) == 1


@pytest.mark.parametrize("body", [b"bad-json", b'{"stock":true}', b'{"stock":-1}', b'{"stock":3.1}'])
def test_failed_post_keeps_original_work(body: bytes) -> None:
    """
    Retain recovery identity when the server response violates its protocol.

    Args:
        body (bytes): Malformed or invalid response body.

    Returns:
        None: A bounded protocol failure retains the original work.
    """
    work = WorkRequest("airwave")
    with Client(CONFIG, transport=httpx.MockTransport(lambda _: httpx.Response(HTTPStatus.OK, content=body))) as client:
        with pytest.raises(ProtocolError) as error:
            client.submit(work)
        assert error.value.work == work


@pytest.mark.parametrize(
    "status,headers",
    [(HTTPStatus.TOO_MANY_REQUESTS, {"Retry-After": "120"}), (HTTPStatus.TEMPORARY_REDIRECT, {"Location": "https://other.example.test"})],
)
def test_retry_after_and_redirects_bound_delivery(status: int, headers: dict[str, str]) -> None:
    """
    Stop at a server retry boundary beyond the configured budget and reject redirects.

    Args:
        status (int): Pressure or redirection response.
        headers (dict[str, str]): Server-supplied timing or destination.

    Returns:
        None: The response causes exactly one transport call.
    """
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        """
        Record one response requiring explicit caller recovery.

        Args:
            request (httpx.Request): Original request.

        Returns:
            httpx.Response: Pressure or redirection.
        """
        seen.append(request)
        return httpx.Response(status, headers=headers)

    with Client(CONFIG, transport=httpx.MockTransport(handler)) as client, pytest.raises(ClientError):
        client.order("airwave")
    assert len(seen) == 1


def test_queued_poll_and_business_rejection() -> None:
    """
    Keep unknown receipt payloads pending and distinguish a stock rejection from transport failure.

    Returns:
        None: The final rejected decision retains its original identity and stock.
    """
    work = WorkRequest("field", delta=-10)
    reads = 0

    def handler(request: httpx.Request) -> httpx.Response:
        """
        Model delayed SQL completion after broker admission.

        Args:
            request (httpx.Request): Submission or receipt lookup.

        Returns:
            httpx.Response: Admission, pending identity or committed stock rejection.
        """
        nonlocal reads
        if request.method == "POST":
            return httpx.Response(HTTPStatus.ACCEPTED, json={**work.wire(), "state": "queued"})
        reads += 1
        if reads == 1:
            return httpx.Response(HTTPStatus.ACCEPTED, json={"requestId": str(work.request_id), "state": "queued"})
        return httpx.Response(HTTPStatus.CONFLICT, json=response(work, "rejected"))

    with Client(CONFIG, transport=httpx.MockTransport(handler)) as client:
        assert client.wait(client.submit(work), interval=0.001) == Outcome(work, "rejected", 5)
    assert reads == 2


def test_receipt_mismatch_generic_conflict_and_deadline() -> None:
    """
    Reject payload changes and preserve queued work when the polling deadline expires.

    Returns:
        None: Mismatch, generic conflict and timeout have distinct bounded failures.
    """
    work = WorkRequest("airwave")
    with pytest.raises(ProtocolError):
        parse_outcome(response(WorkRequest("field")), HTTPStatus.OK, work)
    with Client(
        CONFIG, transport=httpx.MockTransport(lambda _: httpx.Response(HTTPStatus.CONFLICT, json={"error": "invalid-work"}))
    ) as client:
        with pytest.raises(ClientError) as error:
            client.submit(work)
        assert error.value.work == work and error.value.status_code == HTTPStatus.CONFLICT
    with Client(
        CONFIG, transport=httpx.MockTransport(lambda _: httpx.Response(HTTPStatus.ACCEPTED, json=response(work, "queued")))
    ) as client:
        with pytest.raises(CompletionTimeout) as timeout:
            client.wait(Outcome(work, "queued"), timeout=0.0001, interval=1)
        assert timeout.value.work == work


@pytest.mark.parametrize("value", [True, -1, 1.5, "2", None, 2147483648])
def test_catalog_rejects_invalid_stock(value: object) -> None:
    """
    Preserve exact integer stock semantics at the response boundary.

    Args:
        value (object): Invalid external quantity.

    Returns:
        None: Invalid quantities remain protocol failures.
    """
    with pytest.raises(ProtocolError):
        parse_catalog([{"id": "field", "stock": value}])


def test_catalog_metadata_duplicates_and_size() -> None:
    """
    Accept response evolution while rejecting duplicate identities and oversized data.

    Returns:
        None: Metadata is tolerated while identity and byte budgets stay enforced.
    """
    assert parse_catalog([{"id": "field", "stock": 2, "description": "synthetic"}])[0].stock == 2
    for data in ([{"id": "field", "stock": 1}] * 2, [{"id": 1, "stock": 1}]):
        with pytest.raises(ProtocolError):
            parse_catalog(data)
    with Client(
        evolve(CONFIG, response_bytes=8), transport=httpx.MockTransport(lambda _: httpx.Response(HTTPStatus.OK, content=b"x" * 9))
    ) as client:
        with pytest.raises(ProtocolError):
            client.catalog()


def test_environment_precedence_and_private_configuration() -> None:
    """
    Resolve explicit environment inputs ahead of fixture aliases and hide private configuration.

    Returns:
        None: Overrides preserve mount prefixes and caller-owned headers remain unchanged.
    """
    values = {"OUTSYSTEMS_BASE_URL": "https://api.example.test/mount", "IIS_E2E_GATEWAY_URL": "https://fallback.example.test"}
    config = Configuration.read(values)
    assert config.url(False, "demo/read/items") == "https://api.example.test/mount/demo/read/items"
    headers = {"Authorization": "synthetic-secret"}
    config = evolve(config, headers=headers)
    headers.clear()
    assert config.headers["Authorization"] == "synthetic-secret"
    assert "synthetic-secret" not in repr(config) and "example.test" not in repr(config)
    with pytest.raises(ValueError):
        Configuration.read({**values, "OUTSYSTEMS_READ_URL": ""})
    with pytest.raises(ValueError):
        Configuration("https://user:password@example.test")


@given(st.integers(min_value=-1000000, max_value=1000000).filter(lambda value: value != 0))
def test_adjustment_receipt_round_trip(delta: int) -> None:
    """
    Preserve signed adjustment payloads throughout the public response contract.

    Args:
        delta (int): Generated admitted correction.

    Returns:
        None: Every signed correction returns the same original work.
    """
    work = WorkRequest("field", delta=delta)
    assert parse_outcome(response(work), HTTPStatus.OK, work).work == work


def test_retry_date_and_transport_exhaustion() -> None:
    """
    Respect date-based retry boundaries and preserve uncertain work after exhausted transport attempts.

    Returns:
        None: Retry timing and final recovery context remain explicit.
    """
    now = datetime(2026, 12, 1, tzinfo=UTC)
    assert retry_delay(evolve(CONFIG, max_backoff=2), 0, "Tue, 01 Dec 2026 00:00:02 GMT", now) == 2
    work = WorkRequest("airwave")

    def fail(request: httpx.Request) -> httpx.Response:
        """
        Simulate a transport failure after possible remote admission.

        Args:
            request (httpx.Request): Outgoing work request.

        Returns:
            httpx.Response: Unreachable for this fixture.

        Raises:
            httpx.ReadError: The connection fails before a receipt reaches the caller.
        """
        raise httpx.ReadError("Synthetic failure", request=request)

    with Client(CONFIG, transport=httpx.MockTransport(fail)) as client, pytest.raises(TransportError) as error:
        client.submit(work)
    assert error.value.work == work


def test_thread_traffic_accounting_and_fresh_replay() -> None:
    """
    Distinguish queue admission from durable throughput and reuse identities only for explicit replay.

    Returns:
        None: Fresh runs differ in identities and reports account for every input exactly once.
    """
    identity = uuid4()
    cases = generate(["field", "airwave"], 40, seed=3, read_fraction=0.5, run_id=identity)
    assert cases == generate(["field", "airwave"], 40, seed=3, read_fraction=0.5, run_id=identity)
    assert cases != generate(["field", "airwave"], 40, seed=3, read_fraction=0.5)

    def handler(request: httpx.Request) -> httpx.Response:
        """
        Return a catalog or queued write admission.

        Args:
            request (httpx.Request): Generated read or write.

        Returns:
            httpx.Response: Valid catalog or broker acknowledgement.
        """
        if request.method == "GET":
            return httpx.Response(HTTPStatus.OK, json=[{"id": "field", "stock": 5}])
        return httpx.Response(HTTPStatus.ACCEPTED, json={**json.loads(request.content), "state": "queued"})

    with Client(CONFIG, transport=httpx.MockTransport(handler)) as client:
        report = run(client, cases, concurrency=3, completion=False)
        assert report.summary()["attempted"] == 40
        assert report.summary()["complete"] == 0
        assert report.summary()["read"] + report.summary()["queued"] == 40
        assert tuple(row.case for row in report.measurements) == cases
        assert run(client, []).summary()["attempted"] == 0


def test_async_pool_bounded_traffic_and_cancellation() -> None:
    """
    Bound concurrent task creation, close owned pools and propagate cooperative cancellation.

    Returns:
        None: Async traffic stays within three active calls and cancellation reaches the caller.
    """

    async def scenario() -> None:
        """
        Exercise a single event-loop-owned client lifecycle.

        Returns:
            None: All owned tasks and transports close.
        """
        active = peak = 0

        async def handler(request: httpx.Request) -> httpx.Response:
            """
            Yield once to observe actual concurrent admission.

            Args:
                request (httpx.Request): Generated order.

            Returns:
                httpx.Response: Durable completion.
            """
            nonlocal active, peak
            active += 1
            peak = max(peak, active)
            try:
                await asyncio.sleep(0)
                return httpx.Response(HTTPStatus.OK, json={**json.loads(request.content), "state": "complete", "stock": 5})
            finally:
                active -= 1

        async with AsyncClient(CONFIG, transport=httpx.MockTransport(handler)) as client:
            cases = generate(["field"], 30, read_fraction=0)
            report = await run_async(client, cases, concurrency=3)
            assert report.summary()["complete"] == 30
            assert tuple(row.case for row in report.measurements) == cases
        assert peak == 3 and active == 0
        entered = asyncio.Event()

        async def blocked(request: httpx.Request) -> httpx.Response:
            """
            Wait for caller cancellation without timing-dependent synchronization.

            Args:
                request (httpx.Request): Owned request.

            Returns:
                httpx.Response: Unreachable while this fixture remains blocked.
            """
            del request
            entered.set()
            await asyncio.Event().wait()
            return httpx.Response(HTTPStatus.OK)

        async with AsyncClient(CONFIG, transport=httpx.MockTransport(blocked)) as client:
            task = asyncio.create_task(run_async(client, [Case(WorkRequest("field"))]))
            await entered.wait()
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task

    asyncio.run(scenario())


def test_async_retry_and_queued_completion() -> None:
    """
    Preserve async write identity through transport retries and primary receipt polling.

    Returns:
        None: Async outcomes match the synchronous retry and completion contract.
    """

    async def scenario() -> None:
        """
        Simulate one uncertain write followed by admission and completion.

        Returns:
            None: The original payload reaches a checked terminal receipt.
        """
        work = WorkRequest("field", delta=-1)
        submitted: list[bytes] = []
        reads = 0

        async def handler(request: httpx.Request) -> httpx.Response:
            """
            Supply deterministic delivery and receipt states.

            Args:
                request (httpx.Request): Submission or lookup.

            Returns:
                httpx.Response: Admission, pending identity or terminal decision.

            Raises:
                httpx.ReadTimeout: The first submission has uncertain delivery.
            """
            nonlocal reads
            if request.method == "POST":
                submitted.append(request.content)
                if len(submitted) == 1:
                    raise httpx.ReadTimeout("Synthetic uncertain delivery")
                return httpx.Response(HTTPStatus.ACCEPTED, json={**work.wire(), "state": "queued"})
            reads += 1
            if reads == 1:
                return httpx.Response(HTTPStatus.ACCEPTED, json={"requestId": str(work.request_id), "state": "queued"})
            return httpx.Response(HTTPStatus.OK, json=response(work))

        async with AsyncClient(CONFIG, transport=httpx.MockTransport(handler)) as client:
            result = await client.wait(await client.submit(work), interval=0.001)
            assert result == Outcome(work, "complete", 5)
        assert len(submitted) == 2 and len(set(submitted)) == 1 and reads == 2

    asyncio.run(scenario())


def test_failed_receipt_poll_retains_work_in_both_clients() -> None:
    """
    Preserve recovery context after queue admission when the subsequent GET fails.

    Returns:
        None: Transport and HTTP poll failures retain the original write in sync and async paths.
    """
    work = WorkRequest("field", delta=2)

    def handler(request: httpx.Request) -> httpx.Response:
        """
        Make the selected receipt lookup fail after a successful admission.

        Args:
            request (httpx.Request): Receipt lookup or initial write.

        Returns:
            httpx.Response: Broker admission for the initial write.

        Raises:
            httpx.ReadTimeout: The receipt cannot be observed yet.
        """
        if request.method == "POST":
            return httpx.Response(HTTPStatus.ACCEPTED, json={**work.wire(), "state": "queued"})
        raise httpx.ReadTimeout("Synthetic unavailable receipt", request=request)

    config = evolve(CONFIG, attempts=1)
    with Client(config, transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(TransportError) as error:
            client.wait(client.submit(work), interval=0.001)
        assert error.value.work == work

    async def scenario() -> None:
        """
        Apply the same recovery guarantee to an event-loop-owned client.

        Returns:
            None: A poll failure carries its original write.
        """
        async with AsyncClient(config, transport=httpx.MockTransport(handler)) as client:
            with pytest.raises(TransportError) as error:
                await client.wait(await client.submit(work), interval=0.001)
            assert error.value.work == work
        async with AsyncClient(config, transport=httpx.MockTransport(lambda _: httpx.Response(HTTPStatus.SERVICE_UNAVAILABLE))) as client:
            with pytest.raises(ClientError) as unavailable:
                await client.receipt(work)
            assert unavailable.value.work == work and unavailable.value.status_code == HTTPStatus.SERVICE_UNAVAILABLE

    asyncio.run(scenario())


def test_receipt_uuid_identity_accepts_sql_uppercase_and_rejects_other_work() -> None:
    """
    Preserve UUID identity across SQL's uppercase uniqueidentifier projection.

    Returns:
        None: Equivalent casing succeeds; malformed and different identities fail.
    """
    work = WorkRequest("field", request_id=UUID("abcdefab-cdef-4abc-9def-abcdefabcdef"))
    original = response(work)
    original["requestId"] = str(work.request_id).upper()
    assert parse_outcome(original, HTTPStatus.OK, work).work == work
    for identity in ("invalid", None, 42, "00000000-0000-4000-8000-000000000001"):
        invalid = {**original, "requestId": identity}
        with pytest.raises(ProtocolError):
            parse_outcome(invalid, HTTPStatus.OK, work)
