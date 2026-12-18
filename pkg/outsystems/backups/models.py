"""
Define versioned recovery-chain metadata and validate its continuity before publication or restore.
"""

from __future__ import annotations

import re
from typing import Literal
from uuid import UUID

import cattrs
from attrs import frozen

from outsystems.exceptions import BackupError

codec = cattrs.Converter(forbid_extra_keys=True)


def exact_string(value: object, expected: type[str]) -> str:
    """
    Preserve exact wire strings instead of coercing numeric LSN representations.

    Args:
        value (object): Decoded JSON field.
        expected (type[str]): Target primitive supplied by cattrs.

    Returns:
        str: Unchanged wire value.

    Raises:
        TypeError: A metadata field uses another JSON primitive.
    """
    if type(value) is not expected:
        raise TypeError("Recovery metadata requires an exact string")
    return str(value)


def exact_integer(value: object, expected: type[int]) -> int:
    """
    Reject boolean and fractional archive sizes and sequence coordinates.

    Args:
        value (object): Decoded JSON field.
        expected (type[int]): Target primitive supplied by cattrs.

    Returns:
        int: Unchanged exact integer.

    Raises:
        TypeError: A metadata field uses another JSON primitive.
    """
    if type(value) is not expected or not isinstance(value, int):
        raise TypeError("Recovery metadata requires an exact integer")
    return value


codec.register_structure_hook(str, exact_string)
codec.register_structure_hook(int, exact_integer)


@frozen
class Header:
    """
    Bind a native backup to its database family and recovery fork.

    Attributes:
        database (str): Source database name.
        family (str): SQL Server database family UUID.
        fork (str): Recovery fork UUID.
        kind (Literal["full", "log"]): Native backup category.
        first (str): First physical LSN, represented without floating-point conversion.
        last (str): Exclusive upper physical LSN.
        checkpoint (str): Native checkpoint LSN.
        identity (str): Native backup-set UUID.
    """

    database: str
    family: str
    fork: str
    kind: Literal["full", "log"]
    first: str
    last: str
    checkpoint: str
    identity: str

    def validate(self) -> None:
        """
        Reject malformed or unsupported native backup coordinates.

        Returns:
            None: This header has ordered integer LSNs and UUID lineage.

        Raises:
            BackupError: A coordinate or backup category is invalid.
        """
        if self.kind not in ("full", "log") or not self.database or len(self.database) > 128:
            raise BackupError("Invalid native backup identity")
        for value in (self.first, self.last, self.checkpoint):
            if not value.isdecimal():
                raise BackupError("LSNs require exact nonnegative decimal strings")
        if int(self.first) >= int(self.last):
            raise BackupError("Native backup LSN range is empty or reversed")
        for value in (self.family, self.fork, self.identity):
            UUID(value)


@frozen
class Manifest:
    """
    Describe one immutable archive and its immediate recovery predecessor.

    Attributes:
        version (int): Supported wire version.
        sequence (int): Zero-based chain position.
        previous (str | None): Immutable predecessor manifest object.
        archive (str): Immutable tar.gz object.
        header (Header): Verified native backup header.
        sha256 (str): Native backup payload digest.
        size (int): Native backup size before tar/gzip encoding.
    """

    version: int
    sequence: int
    previous: str | None
    archive: str
    header: Header
    sha256: str
    size: int

    def validate(self, previous: Manifest | None) -> None:
        """
        Validate logical progress while admitting SQL Server's required physical log overlap.

        Args:
            previous (Manifest | None): Already validated predecessor, or the full baseline.

        Returns:
            None: The archive extends a continuous recovery chain.

        Raises:
            BackupError: Version, digest, lineage, ordering or LSN coverage differs.
        """
        self.header.validate()
        if self.version != 1 or not re.fullmatch(r"[a-f0-9]{64}", self.sha256) or self.size < 1:
            raise BackupError("Invalid archive manifest")
        if previous is None:
            if self.sequence != 0 or self.previous is not None or self.header.kind != "full":
                raise BackupError("A recovery chain starts with a full baseline")
            return
        if (
            self.header.kind != "log"
            or self.sequence != previous.sequence + 1
            or self.previous is None
            or (self.header.database, self.header.family, self.header.fork)
            != (previous.header.database, previous.header.family, previous.header.fork)
            or int(self.header.first) > int(previous.header.last)
            or int(self.header.last) <= int(previous.header.last)
        ):
            raise BackupError("Recovery chain has a gap, branch change or repeated boundary")


@frozen
class Pending:
    """
    Reserve a durable spool filename before SQL Server can truncate a log backup.

    Attributes:
        identity (str): Caller-generated UUID used for the spool and immutable objects.
        kind (Literal["full", "log"]): Planned backup type.
        sequence (int): Next chain coordinate.
        previous (str | None): Predecessor manifest object.
    """

    identity: str
    kind: Literal["full", "log"]
    sequence: int
    previous: str | None


@frozen
class State:
    """
    Store one atomic publication cursor and an optional resumable native backup attempt.

    Attributes:
        version (int): Supported checkpoint version.
        latest (str | None): Last completely uploaded and committed manifest.
        pending (Pending | None): Durable attempt retained across interruption.
    """

    version: int = 1
    latest: str | None = None
    pending: Pending | None = None
