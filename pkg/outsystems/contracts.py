"""
Keep HTTP and collector orchestration independent of transport implementations.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol
from uuid import UUID

from outsystems.models import AdjustmentReceipt, Inventory, Order, Receipt, StockAdjustment


class Store(Protocol):
    """
    Expose authoritative inventory and durable completion receipts.
    """

    def catalog(self) -> list[Inventory]:
        """
        Read current inventory.

        Returns:
            list[Inventory]: Validated catalog rows.
        """
        ...

    def receipt(self, request_id: UUID) -> Receipt | None:
        """
        Find the durable result for a stable request identity.

        Args:
            request_id (UUID): Selected request.

        Returns:
            Receipt | None: Committed outcome, otherwise pending.
        """
        ...

    def apply(self, order: Order) -> Receipt:
        """
        Apply or replay one idempotent SQL transaction.

        Args:
            order (Order): Validated work.

        Returns:
            Receipt: Durable acceptance or inventory rejection.
        """
        ...

    def adjustment_receipt(self, request_id: UUID) -> AdjustmentReceipt | None:
        """
        Look up an uncached durable inventory correction.

        Args:
            request_id (UUID): Stable adjustment identity.

        Returns:
            AdjustmentReceipt | None: Committed decision or pending state.
        """
        ...

    def adjust(self, adjustment: StockAdjustment) -> AdjustmentReceipt:
        """
        Apply or replay one idempotent stock correction.

        Args:
            adjustment (StockAdjustment): Validated signed correction.

        Returns:
            AdjustmentReceipt: Durable acceptance or stock-bound rejection.
        """
        ...

    def ping(self) -> None:
        """
        Require a usable SQL path.

        Returns:
            None: The database is reachable.
        """
        ...


class Publisher(Protocol):
    """
    Acknowledge work only after the broker's delivery result.
    """

    def publish(self, order: Order) -> None:
        """
        Publish with the stable identity as its Kafka key.

        Args:
            order (Order): Validated work.

        Returns:
            None: Kafka acknowledged delivery.
        """
        ...

    def ping(self) -> None:
        """
        Require broker metadata within a bounded timeout.

        Returns:
            None: The order topic is available.
        """
        ...


class CatalogCache(Protocol):
    """
    Cache inventory while leaving completion receipts authoritative.
    """

    def catalog(self, fetch: Callable[[], list[Inventory]]) -> list[Inventory]:
        """
        Read a generation-scoped cache entry or use SQL.

        Args:
            fetch (Callable[[], list[Inventory]]): Authoritative fallback.

        Returns:
            list[Inventory]: Validated inventory.
        """
        ...

    def invalidate(self) -> None:
        """
        Advance the catalog generation after a committed SQL result.

        Returns:
            None: Invalidation completed or expiry supplies fallback freshness.
        """
        ...


class CacheClient(Protocol):
    """
    Retain only the Redis-compatible operations used by the cache algorithm.
    """

    def get(self, name: str) -> object:
        """
        Read a key without inventing its external value type.

        Args:
            name (str): Owned key.

        Returns:
            object: Value or missing state for checked decoding.
        """
        ...

    def set(self, name: str, value: str, *, ex: int) -> object:
        """
        Store bounded JSON with an explicit freshness interval.

        Args:
            name (str): Generation-scoped key.
            value (str): Validated JSON.
            ex (int): Expiry in seconds.

        Returns:
            object: SDK acknowledgement.
        """
        ...

    def incr(self, name: str) -> object:
        """
        Advance the invalidation generation atomically.

        Args:
            name (str): Owned generation key.

        Returns:
            object: SDK counter result.
        """
        ...

    def close(self) -> None:
        """
        Release owned connections.

        Returns:
            None: The client is closed.
        """
        ...
