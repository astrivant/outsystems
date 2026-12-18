"""
Own pooled asynchronous API calls, stable retries and bounded completion polling.
"""

from __future__ import annotations

import asyncio
import logging
import math
import time as clock
from datetime import UTC, datetime
from http import HTTPStatus
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

import httpx

from outsystems_client.configuration import Configuration
from outsystems_client.exceptions import ClientError, CompletionTimeout, ProtocolError, TransportError
from outsystems_client.models import InventoryItem, Outcome, WorkRequest, parse_catalog, parse_outcome
from outsystems_client.observations import HttpSample
from outsystems_client.protocol import RETRY_STATUSES, decode, retry_delay

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from types import TracebackType

LOGGER = logging.getLogger(__name__)


class AsyncClient:
    """
    Own one reusable HTTP connection pool and every response stream.

    Attributes:
        configuration (Configuration): Explicit endpoints, limits and private headers.
    """

    configuration: Configuration

    def __init__(
        self,
        configuration: Configuration | str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        observe: Callable[[HttpSample], None] | None = None,
    ) -> None:
        """
        Construct a lazy pool whose transport closes with this client.

        Args:
            configuration (Configuration | str): Explicit configuration or primary API URL.
            transport (httpx.AsyncBaseTransport | None): Optional owned HTTPX transport for embedding or tests.
            observe (Callable[[HttpSample], None] | None): Optional thread-safe synchronous sink; sink failures propagate to the caller.
        """
        self.configuration = Configuration(configuration) if isinstance(configuration, str) else configuration
        self._observe = observe
        config = self.configuration
        self._http = httpx.AsyncClient(
            timeout=config.timeout,
            limits=httpx.Limits(max_connections=config.connections, max_keepalive_connections=config.connections),
            headers=config.headers,
            verify=config.tls or True,
            follow_redirects=False,
            trust_env=False,
            transport=transport,
        )

    @classmethod
    def from_env(cls, source: Mapping[str, str] | None = None) -> AsyncClient:
        """
        Resolve the centralized snapshot only at an explicit environment boundary.

        Args:
            source (Mapping[str, str] | None): Explicit inputs, otherwise the package snapshot.

        Returns:
            AsyncClient: New caller-owned client requiring aclose.
        """
        from outsystems_client import env

        return cls(Configuration.read(env if source is None else source))

    async def __aenter__(self) -> AsyncClient:
        """
        Enter the owned client lifecycle.

        Returns:
            AsyncClient: This reusable client.
        """
        return self

    async def __aexit__(self, error_type: type[BaseException] | None, error: BaseException | None, traceback: TracebackType | None) -> None:
        """
        Close the pool on success, failure or cancellation.

        Args:
            error_type (type[BaseException] | None): Active exception class.
            error (BaseException | None): Active exception.
            traceback (TracebackType | None): Interpreter-owned traceback.

        Returns:
            None: Owned connections and streams have closed.
        """
        await self.aclose()

    async def aclose(self) -> None:
        """
        Release the pool; repeated closure remains safe through HTTPX.

        Returns:
            None: Owned connections are closed.
        """
        await self._http.aclose()

    async def _request(self, path: str, *, work: WorkRequest | None = None, fresh: bool = False) -> tuple[int, object]:
        """
        Retry bounded idempotent operations without changing their work envelope.

        Args:
            path (str): Fixed relative API route.
            work (WorkRequest | None): Original write; None selects GET.
            fresh (bool): Request an authoritative catalog snapshot.

        Returns:
            tuple[int, object]: Status and size-bounded decoded JSON.

        Raises:
            ClientError: The HTTP outcome falls outside the operation contract.
            ProtocolError: The response exceeds the byte budget.
            TransportError: Transport attempts were exhausted.
        """
        config = self.configuration
        for attempt in range(config.attempts):
            delay: float | None = None
            status: int | None = None
            server_timing = ""
            server_controller = ""
            sql_budget = ""
            attempt_started = clock.monotonic()
            try:
                async with self._http.stream(
                    "POST" if work else "GET",
                    config.url(work is not None, path),
                    json=work.wire() if work else None,
                    params={"fresh": "true"} if fresh else None,
                ) as response:
                    status = response.status_code
                    server_timing = response.headers.get("Server-Timing", "")[:2048]
                    server_controller = response.headers.get("X-Outsystems-Controller", "")[:16]
                    sql_budget = response.headers.get("X-Outsystems-Sql-Budget", "")[:64]
                    LOGGER.info("API response: operation=%s status=%s attempt=%s", work.operation if work else "read", status, attempt + 1)
                    if status in RETRY_STATUSES:
                        delay = retry_delay(config, attempt, response.headers.get("Retry-After"), datetime.now(UTC))
                        if delay is None:
                            raise ClientError("The API retry budget was exhausted", status, work)
                    elif status not in (HTTPStatus.OK, HTTPStatus.ACCEPTED, HTTPStatus.CONFLICT):
                        raise ClientError("The API rejected the operation", status, work)
                    else:
                        body = bytearray()
                        async for block in response.aiter_bytes():
                            if len(body) + len(block) > config.response_bytes:
                                raise ProtocolError("The API response exceeds its byte budget", status, work)
                            body.extend(block)
                        try:
                            return status, decode(bytes(body))
                        except ProtocolError:
                            raise ProtocolError("The API response requires valid JSON", status, work) from None
            except httpx.TransportError:
                delay = retry_delay(config, attempt, None, datetime.now(UTC))
                if delay is None:
                    raise TransportError("API delivery remains uncertain", work=work) from None
            finally:
                if self._observe is not None:
                    self._observe(
                        HttpSample(
                            "submit" if work else "catalog" if path == "demo/read/items" else "receipt",
                            work is not None,
                            clock.monotonic() - attempt_started,
                            status,
                            server_timing,
                            server_controller,
                            sql_budget,
                        )
                    )
            if delay is not None:
                await asyncio.sleep(delay)
        raise TransportError("API delivery remains uncertain", work=work)

    async def catalog(self, *, fresh: bool = False) -> tuple[InventoryItem, ...]:
        """
        Read validated inventory from the configured read tier.

        Args:
            fresh (bool): Bypass the catalog cache when the server supports it.

        Returns:
            tuple[InventoryItem, ...]: Inventory with unique identities and integer stock.

        Raises:
            ClientError: The server returned a non-catalog status.
        """
        status, value = await self._request("demo/read/items", fresh=fresh)
        if status != HTTPStatus.OK:
            raise ClientError("The inventory read failed", status)
        return parse_catalog(value)

    async def submit(self, work: WorkRequest) -> Outcome:
        """
        Submit one immutable write and distinguish queue admission from SQL completion.

        Args:
            work (WorkRequest): Caller-owned order or stock adjustment.

        Returns:
            Outcome: Queued or terminal result retaining the original work.

        Raises:
            ClientError: A generic conflict lacks a structured receipt.
        """
        status, value = await self._request("demo/write/" + work.operation, work=work)
        if status == HTTPStatus.CONFLICT and (not isinstance(value, dict) or value.get("state") != "rejected"):
            raise ClientError("The write conflicts with inventory or its previous identity", status, work)
        return parse_outcome(value, status, work)

    async def order(self, item_id: str, *, request_id: UUID | None = None) -> Outcome:
        """
        Submit one item order, generating its identity exactly once.

        Args:
            item_id (str): Selected catalog identity.
            request_id (UUID | None): Existing identity for replay, otherwise a new operation.

        Returns:
            Outcome: Admission or completion; use wait for a queued result.
        """
        return await self.submit(WorkRequest(item_id, request_id or uuid4()))

    async def adjust_stock(self, item_id: str, delta: int, *, request_id: UUID | None = None) -> Outcome:
        """
        Submit an idempotent positive restock or negative stock correction.

        Args:
            item_id (str): Existing catalog identity.
            delta (int): Nonzero signed quantity.
            request_id (UUID | None): Existing identity for replay, otherwise a new operation.

        Returns:
            Outcome: Admission or completion retaining the selected delta.
        """
        return await self.submit(WorkRequest(item_id, request_id or uuid4(), delta))

    async def receipt(self, work: WorkRequest) -> Outcome:
        """
        Read a primary-backed receipt without trusting a remote Location redirect.

        Args:
            work (WorkRequest): Original work used to verify the receipt.

        Returns:
            Outcome: Pending or terminal state matching the complete original payload.

        Raises:
            ClientError: A generic conflict lacks a structured receipt.
        """
        try:
            status, value = await self._request("demo/read/" + work.operation + "/" + str(work.request_id))
        except ClientError as error:
            # Receipt failures retain the write identity needed to resume uncertain completion.
            error.work = work
            raise
        if status == HTTPStatus.CONFLICT and (not isinstance(value, dict) or value.get("state") != "rejected"):
            raise ClientError("The receipt conflicts with the requested work", status, work)
        return parse_outcome(value, status, work)

    async def wait(self, outcome: Outcome, *, timeout: float = 30, interval: float = 0.25) -> Outcome:
        """
        Poll a queued result with a deadline checked between bounded HTTP calls.

        Args:
            outcome (Outcome): Previously admitted work.
            timeout (float): Polling budget in seconds, excluding any final active HTTP call.
            interval (float): Positive interval between receipt requests.

        Returns:
            Outcome: Durable completion or rejection.

        Raises:
            ValueError: A polling bound is invalid.
            CompletionTimeout: Work remains queued at the deadline; its identity is retained.
        """
        if any(not math.isfinite(value) or value <= 0 for value in (timeout, interval)):
            raise ValueError("Polling requires finite positive bounds")
        deadline = clock.monotonic() + timeout
        current = outcome
        while not current.terminal:
            remaining = deadline - clock.monotonic()
            if remaining <= 0:
                raise CompletionTimeout("Work remains queued at the polling deadline", work=outcome.work)
            await asyncio.sleep(min(interval, remaining))
            if clock.monotonic() >= deadline:
                raise CompletionTimeout("Work remains queued at the polling deadline", work=outcome.work)
            current = await self.receipt(outcome.work)
        return current
