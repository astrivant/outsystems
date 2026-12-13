"""
Define immutable public inventory, work and completion contracts.
"""

from __future__ import annotations

import re
from http import HTTPStatus
from typing import Literal
from uuid import UUID, uuid4

from attrs import field, frozen
from cattrs import Converter
from cattrs.errors import BaseValidationError

from outsystems_client.exceptions import ProtocolError


# API identifiers remain path-safe; application catalogs determine which IDs exist.
def item_id(value: str) -> str:
    """
    Validate a bounded catalog identity without hardcoding one demonstration's items.

    Args:
        value (str): Catalog item identity.

    Returns:
        str: Unchanged path-safe identity.

    Raises:
        ValueError: The identity falls outside the supported input domain.
    """
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,31}", value):
        raise ValueError("Item IDs require 1-32 path-safe characters")
    return value


def stock(value: object) -> int:
    """
    Require an exact SQL-compatible inventory quantity.

    Args:
        value (object): External quantity.

    Returns:
        int: Bounded nonnegative stock.

    Raises:
        ValueError: The value is boolean, fractional, negative or outside SQL int range.
    """
    if type(value) is not int or not 0 <= value <= 2147483647:
        raise ValueError("Stock requires a nonnegative SQL integer")
    return value


@frozen
class InventoryItem:
    """
    Represent one catalog row.

    Attributes:
        id (str): Server-owned item identity.
        stock (int): Available quantity.
    """

    id: str = field(converter=item_id)
    stock: int = field(converter=stock)


@frozen
class WorkRequest:
    """
    Retain one order or stock adjustment across every transport attempt.

    Attributes:
        item_id (str): Selected catalog item.
        request_id (UUID): Stable identity generated once per new operation.
        delta (int | None): Signed adjustment; None selects an order for one item.
    """

    item_id: str = field(converter=item_id)
    request_id: UUID = field(factory=uuid4)
    delta: int | None = None

    def __attrs_post_init__(self) -> None:
        """
        Reject invalid work before any network activity.

        Returns:
            None: Identity and optional adjustment are valid.

        Raises:
            ValueError: The identity or signed adjustment is invalid.
        """
        if not isinstance(self.request_id, UUID):
            raise ValueError("Work identities require UUID values")
        if self.delta is not None and (type(self.delta) is not int or not -1000000 <= self.delta <= 1000000 or self.delta == 0):
            raise ValueError("Stock adjustments require a nonzero integer within one million units")

    @property
    def operation(self) -> Literal["orders", "inventory-adjustments"]:
        """
        Select the fixed API resource for this work.

        Returns:
            Literal["orders", "inventory-adjustments"]: Stable routing and measurement label.
        """
        return "orders" if self.delta is None else "inventory-adjustments"

    def wire(self) -> dict[str, str | int]:
        """
        Build the bounded public request envelope.

        Returns:
            dict[str, str | int]: Stable identity, item and optional signed delta.
        """
        result: dict[str, str | int] = {"requestId": str(self.request_id), "itemId": self.item_id}
        if self.delta is not None:
            result["delta"] = self.delta
        return result


@frozen
class Outcome:
    """
    Keep broker admission distinct from durable completion or rejection.

    Attributes:
        work (WorkRequest): Original immutable work.
        state (Literal["queued", "complete", "rejected"]): Observed business state.
        stock (int | None): Commit-time quantity for terminal receipts.
    """

    work: WorkRequest
    state: Literal["queued", "complete", "rejected"]
    stock: int | None = None

    @property
    def terminal(self) -> bool:
        """
        Identify outcomes with a durable decision.

        Returns:
            bool: True for completion or rejection.
        """
        return self.state != "queued"


codec = Converter()
codec.register_structure_hook(int, lambda value, _: stock(value))


def parse_catalog(value: object) -> tuple[InventoryItem, ...]:
    """
    Decode inventory while accepting additional response metadata for API evolution.

    Args:
        value (object): External JSON value.

    Returns:
        tuple[InventoryItem, ...]: Validated inventory with unique identities.

    Raises:
        ProtocolError: Rows or stock values violate the public contract.
    """
    try:
        if not isinstance(value, list):
            raise ProtocolError("The inventory response is invalid")
        if any(not isinstance(row, dict) or not isinstance(row.get("id"), str) for row in value):
            raise ProtocolError("The inventory response is invalid")
        rows = tuple(codec.structure(value, list[InventoryItem]))
        if len({row.id for row in rows}) != len(rows):
            raise ProtocolError("The inventory response is invalid")
        return rows
    except BaseValidationError, ValueError, TypeError, AttributeError:
        raise ProtocolError("The inventory response is invalid") from None


def parse_outcome(value: object, status: int, work: WorkRequest) -> Outcome:
    """
    Validate a receipt against its submitted identity and payload.

    Args:
        value (object): External JSON value.
        status (int): HTTP outcome.
        work (WorkRequest): Exact submitted operation.

    Returns:
        Outcome: Checked admission or durable result, including legacy direct IIS acknowledgements.

    Raises:
        ProtocolError: The receipt differs from the submitted work or has invalid quantities/state.
    """
    try:
        if not isinstance(value, dict):
            raise ProtocolError("The work receipt is invalid", status, work)
        # Older IIS deployments return only stock after their idempotent SQL transaction.
        legacy = status == HTTPStatus.OK and set(value) == {"stock"}
        if not legacy:
            # UUID identity survives equivalent case and textual formatting across SQL and JSON transports.
            observed_identity = value.get("requestId")
            if not isinstance(observed_identity, str) or UUID(observed_identity) != work.request_id:
                raise ProtocolError("The work receipt is invalid", status, work)
            # Pending receipt lookups carry the identity until the writer commits its payload.
            pending = status == HTTPStatus.ACCEPTED and value.get("state") == "queued"
            if ("itemId" in value or not pending) and value.get("itemId") != work.item_id:
                raise ProtocolError("The work receipt is invalid", status, work)
            if (
                work.delta is not None
                and ("delta" in value or not pending)
                and (type(value.get("delta")) is not int or value.get("delta") != work.delta)
            ):
                raise ProtocolError("The work receipt is invalid", status, work)
        state = "complete" if legacy else value.get("state")
        if state == "queued" and status == HTTPStatus.ACCEPTED:
            return Outcome(work, "queued")
        if state == "complete" and status == HTTPStatus.OK:
            return Outcome(work, "complete", stock(value.get("stock")))
        if state == "rejected" and status == HTTPStatus.CONFLICT:
            return Outcome(work, "rejected", stock(value.get("stock")))
        raise ProtocolError("The work receipt is invalid", status, work)
    except ValueError, TypeError:
        raise ProtocolError("The work receipt is invalid", status, work) from None
