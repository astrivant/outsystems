"""
Execute canonical, parameter-bound IIS and Python order transactions through Microsoft's SQL SDK.
"""

from __future__ import annotations

import json
from contextlib import closing
from importlib.resources import files
from typing import TYPE_CHECKING
from uuid import UUID

import mssql_python
from attrs import frozen

from outsystems.exceptions import ConflictingWork, DependencyUnavailable
from outsystems.models import AdjustmentReceipt, Inventory, Order, Receipt, StockAdjustment, codec

if TYPE_CHECKING:
    from collections.abc import Mapping

    from outsystems.configuration import Settings


def query(name: str) -> str:
    """
    Load one repository-owned SQL resource.

    Args:
        name (str): Fixed caller-selected filename.

    Returns:
        str: SQL source shipped with the package.
    """
    return files("outsystems").joinpath("sql", name).read_text(encoding="utf-8")


@frozen
class SqlStore:
    """
    Own short, bounded SQL sessions without sharing connections across HTTP threads.

    Attributes:
        settings (Settings): Immutable process configuration.
    """

    settings: Settings

    def connection(self, database: str = "outsystems") -> mssql_python.Connection:
        """
        Separate login and per-statement timeout boundaries.

        Args:
            database (str): Application database or explicit bootstrap master.

        Returns:
            mssql_python.Connection: Caller-owned connection requiring close.
        """
        connection = mssql_python.connect(self.settings.sql(database), autocommit=True, timeout=3)
        connection.timeout = 5
        return connection

    def rows(self, name: str, parameters: tuple[str | int, ...] = ()) -> object:
        """
        Decode a SQL JSON result while preserving connection ownership.

        Args:
            name (str): Fixed SQL resource name.
            parameters (tuple[str | int, ...]): Bound positional values.

        Returns:
            object: Decoded external JSON for typed validation.

        Raises:
            DependencyUnavailable: SQL fails or returns an invalid JSON chunk.
        """
        try:
            with closing(self.connection()) as connection:
                cursor = connection.cursor()
                cursor.execute((query("lookup-parameters.sql") if parameters else "") + query(name), parameters)
                chunks: list[str] = []
                for row in cursor.fetchall():
                    value: object = row[0]
                    if not isinstance(value, str):
                        raise DependencyUnavailable("SQL returned an invalid JSON result")
                    chunks.append(value)
                return json.loads("".join(chunks) or "[]")
        except (mssql_python.Error, json.JSONDecodeError) as error:
            raise DependencyUnavailable("The SQL query failed") from error

    def catalog(self) -> list[Inventory]:
        """
        Read and validate the complete catalog.

        Returns:
            list[Inventory]: Authoritative inventory.
        """
        return codec.structure(self.rows("catalog.sql"), list[Inventory])

    def receipt(self, request_id: UUID) -> Receipt | None:
        """
        Read a completion receipt directly from the primary.

        Args:
            request_id (UUID): Stable work identity.

        Returns:
            Receipt | None: Committed result or pending state.
        """
        rows = codec.structure(self.rows("receipt.sql", (str(request_id),)), list[Receipt])
        return rows[0] if rows else None

    def apply(self, order: Order) -> Receipt:
        """
        Reconcile uncertain SQL outcomes against a durable receipt before Kafka acknowledgement.

        Args:
            order (Order): Validated order envelope.

        Returns:
            Receipt: Durable acceptance or inventory rejection.

        Raises:
            DependencyUnavailable: A durable outcome remains unavailable.
            ConflictingWork: An existing identity belongs to another item.
        """
        try:
            with closing(self.connection()) as connection:
                cursor = connection.cursor()
                cursor.execute(query("order-parameters.sql") + query("order.sql"), (str(order.request_id), order.item_id))
                # Reading all results forces statement completion before releasing the session.
                while cursor.nextset():
                    pass
        except mssql_python.Error:
            # Inventory rejection commits its receipt before throwing; an uncertain commit is resolved the same way.
            pass
        receipt = self.receipt(order.request_id)
        if receipt is None:
            raise DependencyUnavailable("SQL completion remains pending")
        if receipt.item_id != order.item_id:
            raise ConflictingWork("The identity belongs to another item")
        return receipt

    def adjustment_receipt(self, request_id: UUID) -> AdjustmentReceipt | None:
        """
        Resolve an adjustment directly against its durable SQL receipt.

        Args:
            request_id (UUID): Selected operation identity.

        Returns:
            AdjustmentReceipt | None: Validated terminal decision or pending state.
        """
        rows = codec.structure(self.rows("adjustment-receipt.sql", (str(request_id),)), list[AdjustmentReceipt])
        return rows[0] if rows else None

    def adjust(self, adjustment: StockAdjustment) -> AdjustmentReceipt:
        """
        Reconcile correction delivery with its atomic SQL receipt.

        Args:
            adjustment (StockAdjustment): Original immutable correction.

        Returns:
            AdjustmentReceipt: Durable acceptance or stock-bound rejection.

        Raises:
            DependencyUnavailable: A durable decision remains unavailable.
            ConflictingWork: A replay changes the original item or delta.
        """
        try:
            with closing(self.connection()) as connection:
                cursor = connection.cursor()
                cursor.execute(
                    query("adjustment-parameters.sql") + query("adjustment.sql"),
                    (str(adjustment.request_id), adjustment.item_id, adjustment.delta),
                )
                while cursor.nextset():
                    pass
        except mssql_python.Error:
            # Rejections commit their receipt before raising; uncertain commits use the same lookup.
            pass
        receipt = self.adjustment_receipt(adjustment.request_id)
        if receipt is None:
            raise DependencyUnavailable("SQL completion remains pending")
        if (receipt.item_id, receipt.delta) != (adjustment.item_id, adjustment.delta):
            raise ConflictingWork("The identity belongs to another adjustment")
        return receipt

    def ping(self) -> None:
        """
        Require a bounded authoritative catalog query.

        Returns:
            None: The SQL read path is usable.
        """
        self.catalog()

    def bootstrap(self, source: Mapping[str, str]) -> None:
        """
        Initialize the same schema and scoped logins used by IIS.

        Args:
            source (Mapping[str, str]): Central snapshot containing the two bootstrap role credentials.

        Returns:
            None: Canonical bootstrap and schema execution completed.

        Raises:
            ValueError: Role credentials fall outside the existing bootstrap contract.
            DependencyUnavailable: The bootstrap SQL operation fails.
        """
        credentials = tuple(source.get(name, "") for name in ("SQL_READ_PASSWORD", "SQL_WRITE_PASSWORD"))
        if any(len(value) < 32 or len(value) > 128 for value in credentials):
            raise ValueError("Role credentials require 32-128 characters")
        try:
            with closing(self.connection("master")) as connection:
                cursor = connection.cursor()
                cursor.execute(query("bootstrap-parameters.sql") + query("bootstrap.sql"), credentials)
                while cursor.nextset():
                    pass
            with closing(self.connection()) as connection:
                cursor = connection.cursor()
                cursor.execute(query("schema.sql"))
                while cursor.nextset():
                    pass
        except mssql_python.Error as error:
            raise DependencyUnavailable("SQL bootstrap failed") from error
