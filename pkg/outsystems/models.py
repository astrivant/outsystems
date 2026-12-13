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

    def wire(self) -> dict[str, str]:
        """
        Project the public HTTP and Kafka envelope.

        Returns:
            dict[str, str]: Canonical request identity and item.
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


codec = Converter(forbid_extra_keys=True)
codec.register_structure_hook(int, lambda value, _: nonnegative(value))
codec.register_structure_hook(UUID, lambda value, _: UUID(value))
codec.register_structure_hook(
    Order,
    make_dict_structure_fn(Order, codec, request_id=override(rename="requestId"), item_id=override(rename="itemId")),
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
