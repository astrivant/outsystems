"""
Provide generation-scoped Dragonfly cache-aside reads with SQL fallback.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from typing import TYPE_CHECKING

from attrs import frozen
from cattrs.errors import ClassValidationError
from redis import Redis
from redis.exceptions import RedisError

from outsystems.models import Inventory, codec

if TYPE_CHECKING:
    from outsystems.configuration import Settings
    from outsystems.contracts import CacheClient
    from outsystems.telemetry import EdgeMetrics

LOGGER = logging.getLogger(__name__)


@frozen
class DragonflyCache:
    """
    Fence stale cache fills using a generation sampled before the SQL query.
    """

    _client: CacheClient
    _ttl: int
    _telemetry: EdgeMetrics | None = None

    @classmethod
    def create(cls, settings: Settings, telemetry: EdgeMetrics | None = None) -> DragonflyCache:
        """
        Allocate the maintained Redis SDK client with bounded connections.

        Args:
            settings (Settings): Central cache configuration.
            telemetry (EdgeMetrics | None): Optional process-owned boundary observations.

        Returns:
            DragonflyCache: Owned cache adapter with lazy network establishment.
        """
        client = Redis(
            host=settings.cache_host,
            port=settings.cache_port,
            password=settings.cache_password or None,
            decode_responses=True,
            socket_timeout=1,
            socket_connect_timeout=1,
            max_connections=settings.threads + 2,
        )
        return cls(client, settings.cache_ttl, telemetry)

    def _measure(self, operation: str) -> AbstractContextManager[None]:
        """
        Select caller-owned instrumentation without introducing an ambient observer.

        Args:
            operation (str): Code-owned finite cache operation label.

        Returns:
            AbstractContextManager[None]: One measured boundary or a no-op context.
        """
        return self._telemetry.scope("dragonfly", operation) if self._telemetry is not None else nullcontext()

    def catalog(self, fetch: Callable[[], list[Inventory]]) -> list[Inventory]:
        """
        Use validated cached JSON or fetch SQL under the sampled generation.

        Args:
            fetch (Callable[[], list[Inventory]]): Authoritative fallback.

        Returns:
            list[Inventory]: Validated inventory, including cache-failure fallback.
        """
        key: str | None = None
        try:
            with self._measure("generation"):
                generation = self._client.get("catalog:generation") or "0"
            if isinstance(generation, str) and generation.isdecimal() and len(generation) <= 20:
                key = "catalog:data:" + generation
                with self._measure("get"):
                    value = self._client.get(key)
                if value is not None:
                    if isinstance(value, (str, bytes, bytearray)):
                        return codec.structure(json.loads(value), list[Inventory])
        except RedisError, json.JSONDecodeError, ClassValidationError:
            LOGGER.info("Catalog cache unavailable; selecting SQL")
        rows = fetch()
        if key is not None:
            try:
                with self._measure("set"):
                    self._client.set(key, json.dumps(codec.unstructure(rows)), ex=self._ttl)
            except RedisError:
                LOGGER.info("Catalog cache fill unavailable")
        return rows

    def invalidate(self) -> None:
        """
        Fence earlier cache fills after SQL commits; TTL bounds failure fallback.

        Returns:
            None: Generation advanced or cache expiry supplies fallback freshness.
        """
        try:
            with self._measure("invalidate"):
                self._client.incr("catalog:generation")
        except RedisError:
            LOGGER.info("Catalog cache invalidation unavailable; retaining expiry fallback")

    def close(self) -> None:
        """
        Close all owned cache connections after HTTP and collector draining.

        Returns:
            None: The pool is disconnected.
        """
        self._client.close()
