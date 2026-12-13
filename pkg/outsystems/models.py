"""
Validate immutable order envelopes, SQL receipts and cached catalog rows.
"""

from __future__ import annotations

from uuid import UUID

from attrs import field, frozen, validators
from cattrs import Converter
from cattrs.errors import ClassValidationError
from cattrs.gen import make_dict_structure_fn, override

from outsystems.exceptions import InvalidWork

ITEMS = ("airwave", "field", "link")
MAX_ADJUSTMENT_DELTA = 1000000
WIRE_NAMES = {"request_id": "requestId", "item_id": "itemId"}


def nonnegative(value: object) -> int:
    """
    Require an actual nonnegative integer for persisted stock.

    Args:
        value (object): Candidate quantity.

    Returns:
        int: Validated quantity.

    Raises:
        ValueError: The quantity has another type or falls below zero.
    """
    if type(value) is not int or value < 0:
        raise ValueError("Stock requires a nonnegative integer")
    return value


def boolean(value: object) -> bool:
    """
    Keep JSON booleans distinct from integer stock in cattrs dispatch.

    Args:
        value (object): External acceptance flag.

    Returns:
        bool: Exact boolean decision.

    Raises:
        ValueError: The external value has another type.
    """
    if type(value) is not bool:
        raise ValueError("Acceptance requires a boolean")
    return value


@frozen
class Order:
    """
    Bind an idempotency identity to one supported inventory item.

    Attributes:
        request_id (UUID): Stable identity reused after uncertain delivery.
        item_id (str): Selected synthetic catalog item.
    """

    request_id: UUID
    item_id: str = field(validator=validators.in_(ITEMS))

    def wire(self) -> dict[str, str | int]:
        """
        Project the public HTTP and Kafka envelope.

        Returns:
            dict[str, str | int]: Canonical request identity and item.
        """
        return {"requestId": str(self.request_id), "itemId": self.item_id}


@frozen
class Inventory:
    """
    Represent one validated catalog row.

    Attributes:
        id (str): Synthetic item identity.
        stock (int): Available inventory.
    """

    id: str = field(validator=validators.in_(ITEMS))
    stock: int = field(converter=nonnegative)


@frozen
class Receipt:
    """
    Preserve the durable SQL outcome independently of Kafka acknowledgement.

    Attributes:
        request_id (UUID): Stable work identity.
        item_id (str): Item bound to this identity.
        accepted (bool): Whether SQL committed the stock decrement.
        stock (int): Quantity captured when this outcome was committed.
    """

    request_id: UUID
    item_id: str = field(validator=validators.in_(ITEMS))
    accepted: bool = field(validator=validators.instance_of(bool))
    stock: int = field(converter=nonnegative)

    def wire(self) -> dict[str, str | int]:
        """
        Project the completion result without credentials or transport metadata.

        Returns:
            dict[str, str | int]: Terminal state and its committed stock value.
        """
        return {
            "requestId": str(self.request_id),
            "itemId": self.item_id,
            "state": "complete" if self.accepted else "rejected",
            "stock": self.stock,
        }


def adjustment_delta(value: object) -> int:
    """
    Validate a bounded, signed stock correction.

    Args:
        value (object): External adjustment quantity.

    Returns:
        int: Nonzero signed quantity within one million units.

    Raises:
        ValueError: The quantity has another type or exceeds the admitted range.
    """
    if type(value) is not int or value == 0 or abs(value) > MAX_ADJUSTMENT_DELTA:
        raise ValueError("Adjustments require a nonzero integer within one million units")
    return value


@frozen
class StockAdjustment(Order):
    """
    Bind a stock correction to its own durable operation identity.

    Attributes:
        delta (int): Signed stock change for an existing catalog item.
    """

    delta: int = field(converter=adjustment_delta)

    def wire(self) -> dict[str, str | int]:
        """
        Include an explicit broker discriminator alongside the adjustment payload.

        Returns:
            dict[str, str | int]: Stable adjustment envelope.
        """
        return {"requestId": str(self.request_id), "itemId": self.item_id, "delta": self.delta, "operation": "adjust-stock"}


@frozen
class AdjustmentReceipt(Receipt):
    """
    Preserve the exact signed correction with its commit-time outcome.

    Attributes:
        delta (int): Original adjustment, checked during idempotent replay.
    """

    delta: int = field(converter=adjustment_delta)

    def wire(self) -> dict[str, str | int]:
        """
        Project the terminal stock correction receipt.

        Returns:
            dict[str, str | int]: Identity, delta, terminal state and stock.
        """
        return {
            "requestId": str(self.request_id),
            "itemId": self.item_id,
            "delta": self.delta,
            "state": "complete" if self.accepted else "rejected",
            "stock": self.stock,
        }


codec = Converter(forbid_extra_keys=True)
codec.register_structure_hook(int, lambda value, _: nonnegative(value))
codec.register_structure_hook(bool, lambda value, _: boolean(value))
codec.register_structure_hook(UUID, lambda value, _: UUID(value))
codec.register_structure_hook(
    Order,
    make_dict_structure_fn(
        Order, codec, request_id=override(rename=WIRE_NAMES["request_id"]), item_id=override(rename=WIRE_NAMES["item_id"])
    ),
)


def parse_order(value: object) -> Order:
    """
    Admit a strict HTTP or Kafka work envelope.

    Args:
        value (object): Decoded external JSON.

    Returns:
        Order: Validated immutable work.

    Raises:
        InvalidWork: A field is missing, extra, malformed or outside the catalog.
    """
    try:
        return codec.structure(value, Order)
    except (ClassValidationError, ValueError, TypeError, AttributeError) as error:
        raise InvalidWork("The order envelope is invalid") from error


codec.register_structure_hook(
    StockAdjustment,
    make_dict_structure_fn(
        StockAdjustment,
        codec,
        request_id=override(rename=WIRE_NAMES["request_id"]),
        item_id=override(rename=WIRE_NAMES["item_id"]),
        delta=override(struct_hook=lambda value, _: adjustment_delta(value)),
    ),
)
codec.register_structure_hook(
    AdjustmentReceipt,
    make_dict_structure_fn(AdjustmentReceipt, codec, delta=override(struct_hook=lambda value, _: adjustment_delta(value))),
)


def parse_adjustment(value: object) -> StockAdjustment:
    """
    Admit a strict adjustment envelope at the HTTP or Kafka boundary.

    Args:
        value (object): Decoded request with identity, item and signed delta.

    Returns:
        StockAdjustment: Validated immutable correction.

    Raises:
        InvalidWork: Fields are missing, extra, malformed or outside the catalog.
    """
    try:
        return codec.structure(value, StockAdjustment)
    except (ClassValidationError, ValueError, TypeError, AttributeError) as error:
        raise InvalidWork("The stock adjustment envelope is invalid") from error
