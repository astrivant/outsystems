"""
Publish resumable native backups and preflight complete restore chains before touching live data.
"""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path
from threading import Event
from typing import TYPE_CHECKING, Literal, Protocol
from uuid import UUID, uuid4

from outsystems.backups.models import Header, Manifest, Pending, State
from outsystems.exceptions import BackupError

if TYPE_CHECKING:
    from outsystems.backups.configuration import BackupSettings

LOGGER = logging.getLogger(__name__)


class Sql(Protocol):
    """
    Describe the session-owned native SQL operations used by recovery orchestration.
    """

    def lock(self) -> None:
        """
        Acquire exclusive database recovery ownership.

        Returns:
            None: Ownership lasts through session closure.
        """
        ...

    def capture(self, path: Path, kind: Literal["full", "log"]) -> None:
        """
        Write a checksummed native file at a reserved path.

        Args:
            path (Path): Reserved spool path.
            kind (Literal["full", "log"]): Native backup category.

        Returns:
            None: The complete file is available.
        """
        ...

    def header(self, path: Path) -> Header:
        """
        Verify a native file and read its recovery coordinates.

        Args:
            path (Path): Complete native file.

        Returns:
            Header: Validated native identity.
        """
        ...

    def restore(self, path: Path, header: Header, replace: bool) -> None:
        """
        Apply a verified set with recovery withheld.

        Args:
            path (Path): Native file.
            header (Header): Verified recovery identity.
            replace (bool): Explicit replacement approval.

        Returns:
            None: The target remains in RESTORING.
        """
        ...

    def recover(self) -> None:
        """
        Complete recovery after every selected set was applied.

        Returns:
            None: The target is online.
        """
        ...


class Store(Protocol):
    """
    Describe generation-fenced checkpoints and immutable archive publication.
    """

    def state(self) -> tuple[State, int]:
        """
        Read the current checkpoint and its generation.

        Returns:
            tuple[State, int]: Checked pointer and observed generation.
        """
        ...

    def checkpoint(self, state: State, generation: int) -> int:
        """
        Conditionally advance a checkpoint.

        Args:
            state (State): New pointer.
            generation (int): Expected generation.

        Returns:
            int: Newly stored generation.
        """
        ...

    def manifest(self, key: str) -> Manifest:
        """
        Read one immutable manifest.

        Args:
            key (str): Selected object name.

        Returns:
            Manifest: Typed metadata.
        """
        ...

    def publish(self, key: str, manifest: Manifest, path: Path, cancel: Event) -> None:
        """
        Durably publish one archive and immutable manifest.

        Args:
            key (str): Manifest object name.
            manifest (Manifest): Checked archive metadata.
            path (Path): Complete native file.
            cancel (Event): Shutdown request.

        Returns:
            None: Immutable objects are complete.
        """
        ...

    def extract(self, manifest: Manifest, path: Path, cancel: Event) -> None:
        """
        Download and verify one payload into an exclusive destination.

        Args:
            manifest (Manifest): Expected archive.
            path (Path): Exclusive native file destination.
            cancel (Event): Shutdown request.

        Returns:
            None: The native digest and size match.
        """
        ...


def dump(settings: BackupSettings, sql: Sql, store: Store, cancel: Event) -> str:
    """
    Resume a reserved attempt or publish the next non-repeated logical LSN interval.

    Args:
        settings (BackupSettings): Central configuration.
        sql (Sql): Session-owned SQL adapter.
        store (Store): Conditional object store.
        cancel (Event): Cooperative shutdown request.

    Returns:
        str: Published immutable manifest object name.

    Raises:
        BackupError: State, native file, lineage or recovery continuity is invalid.
        InterruptedError: Hashing or publication was cancelled.
    """
    sql.lock()
    state, generation = store.state()
    if state.version != 1:
        raise BackupError("Unsupported checkpoint version")
    previous = store.manifest(state.latest) if state.latest else None
    if previous and previous.header.database != settings.database:
        raise BackupError("The checkpoint belongs to another database")
    pending = state.pending
    if pending is None:
        pending = Pending(str(uuid4()), "log" if previous else "full", previous.sequence + 1 if previous else 0, state.latest)
        generation = store.checkpoint(State(latest=state.latest, pending=pending), generation)
    if (
        pending.previous != state.latest
        or pending.sequence != (previous.sequence + 1 if previous else 0)
        or pending.kind != ("log" if previous else "full")
    ):
        raise BackupError("Pending backup differs from its committed predecessor")
    identity = str(UUID(pending.identity))
    path = settings.spool / (identity + ".native")
    settings.spool.mkdir(parents=True, exist_ok=True)
    LOGGER.info("Native backup attempt started: kind=%s sequence=%s resume=%s", pending.kind, pending.sequence, path.exists())
    # A completed log backup can already have truncated the engine log. Retain and reuse its exact persistent file.
    if path.is_symlink():
        raise BackupError("The reserved spool file is a symbolic link")
    if not path.exists():
        sql.capture(path, pending.kind)
    header = sql.header(path)
    if header.database != settings.database or header.kind != pending.kind:
        raise BackupError("Native file differs from the reserved database or category")
    size = path.stat().st_size
    if not 0 < size <= settings.max_bytes:
        raise BackupError("Native backup exceeds its configured size budget")
    with path.open("rb") as stream:
        checksum = hashlib.sha256()
        while block := stream.read(1048576):
            if cancel.is_set():
                raise InterruptedError("Native hashing cancelled")
            checksum.update(block)
        digest = checksum.hexdigest()
    key = settings.prefix.rstrip("/") + "/manifests/" + identity + ".json"
    archive = settings.prefix.rstrip("/") + "/archives/" + identity + ".tar.gz"
    manifest = Manifest(1, pending.sequence, pending.previous, archive, header, digest, size)
    manifest.validate(previous)
    store.publish(key, manifest, path, cancel)
    if cancel.is_set():
        raise InterruptedError("Backup publication interrupted before checkpoint commit")
    store.checkpoint(State(latest=key), generation)
    # Cleanup follows the durable commit; a failed unlink leaves recoverable data rather than changing the cursor.
    try:
        path.unlink()
    except OSError as error:
        LOGGER.warning("Published spool cleanup failed: type=%s", type(error).__name__)
    LOGGER.info("Backup committed: kind=%s sequence=%s native_bytes=%s", pending.kind, pending.sequence, size)
    return key


def chain(store: Store, selected: str) -> list[Manifest]:
    """
    Resolve and validate a bounded complete recovery chain before downloading any payload.

    Args:
        store (Store): Selected chain store.
        selected (str): Explicit final manifest object.

    Returns:
        list[Manifest]: Full baseline followed by ordered log increments.

    Raises:
        BackupError: The chain cycles, exceeds its bound or has invalid lineage/coverage.
    """
    if not selected:
        raise BackupError("Restore requires an immutable manifest selection")
    result: list[Manifest] = []
    seen: set[str] = set()
    current: str | None = selected
    while current:
        if current in seen or len(result) >= 4096:
            raise BackupError("Recovery chain cycles or exceeds 4096 archives")
        seen.add(current)
        item = store.manifest(current)
        result.append(item)
        current = item.previous
    result.reverse()
    previous = None
    for item in result:
        item.validate(previous)
        previous = item
    return result


def restore(settings: BackupSettings, sql: Sql, store: Store, selected: str, confirm: str, replace: bool, cancel: Event) -> int:
    """
    Verify every selected file before placing the target into a native restore sequence.

    Args:
        settings (BackupSettings): Target SQL and staging configuration.
        sql (Sql): Session-owned SQL adapter.
        store (Store): Read-only archive store.
        selected (str): Explicit final manifest object.
        confirm (str): Operator confirmation matching the target database.
        replace (bool): Explicit existing-data replacement approval.
        cancel (Event): Cooperative shutdown request.

    Returns:
        int: Number of verified native sets restored.

    Raises:
        BackupError: Confirmation, total size, native metadata or archive integrity differs.
        InterruptedError: Restore was cancelled before recovery completed.
    """
    if confirm != settings.database or not replace:
        raise BackupError("Restore requires the exact target database and explicit replacement approval")
    items = chain(store, selected)
    if sum(item.size for item in items) > settings.max_bytes:
        raise BackupError("Complete restore chain exceeds its staging budget")
    sql.lock()
    settings.spool.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    operation = uuid4().hex
    try:
        for index, item in enumerate(items):
            path = settings.spool / f"restore-{operation}-{index}.native"
            paths.append(path)
            store.extract(item, path, cancel)
            if sql.header(path) != item.header:
                raise BackupError("Native header differs from its immutable manifest")
        LOGGER.info("Restore preflight passed: sets=%s native_bytes=%s", len(items), sum(item.size for item in items))
        for path, item in zip(paths, items, strict=True):
            if cancel.is_set():
                raise InterruptedError("Restore cancelled; the target may require recovery")
            sql.restore(path, item.header, replace)
        sql.recover()
        LOGGER.info("Restore completed: sets=%s", len(items))
        return len(items)
    finally:
        for path in paths:
            path.unlink(missing_ok=True)
