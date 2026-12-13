"""
Provide deterministic application-boundary fakes without replacing SDK integration acceptance.
"""

from __future__ import annotations

from uuid import UUID

from attrs import define, field
from outsystems.exceptions import DependencyUnavailable
from outsystems.models import AdjustmentReceipt, Inventory, Order, Receipt, StockAdjustment
from redis.exceptions import ConnectionError as CacheUnavailable


@define
class MemoryStore:
    """
    Expose explicit SQL outcomes to HTTP contract tests.

    Attributes:
        receipts (dict[UUID, Receipt]): Test-selected durable results.
        receipt_reads (int): Observed receipt calls.
        available (bool): Explicit SQL availability.
    """

    receipts: dict[UUID, Receipt] = field(factory=dict)
    receipt_reads: int = 0
    available: bool = True

    def catalog(self) -> list[Inventory]:
        """
        Return synthetic inventory or the selected dependency failure.

        Returns:
            list[Inventory]: Three known catalog rows.

        Raises:
            DependencyUnavailable: The fixture selected SQL failure.
        """
        if not self.available:
            raise DependencyUnavailable("Synthetic SQL failure")
        return [Inventory("airwave", 12), Inventory("field", 5), Inventory("link", 8)]

    def receipt(self, request_id: UUID) -> Receipt | None:
        """
        Count authoritative completion lookups.

        Args:
            request_id (UUID): Selected identity.

        Returns:
            Receipt | None: Test-selected result or pending state.
        """
        self.receipt_reads += 1
        self.ping()
        return self.receipts.get(request_id)

    def apply(self, order: Order) -> Receipt:
        """
        Return a test-selected SQL outcome for orchestration tests.

        Args:
            order (Order): Validated input.

        Returns:
            Receipt: Preconfigured terminal result.
        """
        return self.receipts[order.request_id]

    def adjustment_receipt(self, request_id: UUID) -> AdjustmentReceipt | None:
        """
        Return the explicitly configured adjustment receipt.

        Args:
            request_id (UUID): Selected correction identity.

        Returns:
            AdjustmentReceipt | None: Terminal correction or pending state.
        """
        result = self.receipt(request_id)
        return result if isinstance(result, AdjustmentReceipt) else None

    def adjust(self, adjustment: StockAdjustment) -> AdjustmentReceipt:
        """
        Require a preconfigured terminal adjustment.

        Args:
            adjustment (StockAdjustment): Original correction.

        Returns:
            AdjustmentReceipt: Fixture-selected decision.
        """
        result = self.adjustment_receipt(adjustment.request_id)
        assert result is not None
        return result

    def ping(self) -> None:
        """
        Reuse the explicit availability boundary.

        Returns:
            None: SQL is available.
        """
        self.catalog()


@define
class MemoryPublisher:
    """
    Expose explicit broker acknowledgement outcomes.

    Attributes:
        orders (list[Order]): Acknowledged envelopes.
        available (bool): Selected broker availability.
    """

    orders: list[Order] = field(factory=list)
    available: bool = True

    def publish(self, order: Order) -> None:
        """
        Record an envelope only after the acknowledgement boundary passes.

        Args:
            order (Order): Admitted envelope.

        Returns:
            None: The fake broker acknowledged admission.
        """
        self.ping()
        self.orders.append(order)

    def ping(self) -> None:
        """
        Require the selected broker availability.

        Returns:
            None: The broker is available.

        Raises:
            DependencyUnavailable: The fixture selected broker failure.
        """
        if not self.available:
            raise DependencyUnavailable("Synthetic broker failure")


@define
class MemoryCache:
    """
    Retain only Redis-compatible operations required by generation-fencing tests.

    Attributes:
        values (dict[str, str]): Explicit cache contents.
        expires (dict[str, int]): Observed freshness intervals.
        available (bool): Selected cache availability.
    """

    values: dict[str, str] = field(factory=dict)
    expires: dict[str, int] = field(factory=dict)
    available: bool = True

    def get(self, name: str) -> object:
        """
        Read explicit fixture state.

        Args:
            name (str): Requested key.

        Returns:
            object: Stored text or missing state.

        Raises:
            CacheUnavailable: The fixture selected cache failure.
        """
        if not self.available:
            raise CacheUnavailable("Synthetic cache failure")
        return self.values.get(name)

    def set(self, name: str, value: str, *, ex: int) -> object:
        """
        Record a cache fill and its freshness interval.

        Args:
            name (str): Generation-scoped key.
            value (str): Validated JSON.
            ex (int): Expiry seconds.

        Returns:
            object: Successful acknowledgement.
        """
        self.values[name] = value
        self.expires[name] = ex
        return True

    def incr(self, name: str) -> object:
        """
        Advance the fixture's invalidation generation.

        Args:
            name (str): Generation key.

        Returns:
            object: Resulting integer.
        """
        value = int(self.values.get(name, "0")) + 1
        self.values[name] = str(value)
        return value

    def close(self) -> None:
        """
        Complete the fixture's no-resource lifecycle.

        Returns:
            None: The fixture is closed.
        """
