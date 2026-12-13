"""
Exercise interruption recovery, exact LSN progress and restore preflight with deterministic adapters.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from threading import Event
from typing import Literal
from uuid import UUID

from outsystems.backups.configuration import BackupSettings
from outsystems.backups.models import Header, Manifest, State, codec
from outsystems.exceptions import BackupError


class SqlFixture:
    """
    Model completed native files and count every potentially destructive operation.
    """

    def __init__(self) -> None:
        """
        Initialize deterministic engine counters.

        """
        self.captures = 0
        self.restores = 0
        self.recoveries = 0
        self.locks = 0
        self.gap = False

    def lock(self) -> None:
        """
        Count ownership admission.

        Returns:
            None: The fake session owns its recovery boundary.
        """
        self.locks += 1

    def capture(self, path: Path, kind: Literal["full", "log"]) -> None:
        """
        Persist one deterministic native header and payload.

        Args:
            path (Path): Reserved native path.
            kind (Literal["full", "log"]): Requested native category.

        Returns:
            None: One complete file is available.
        """
        self.captures += 1
        first = self.captures * 100 + (50 if self.gap else 0)
        value = Header(
            "outsystems", str(UUID(int=1)), str(UUID(int=2)), kind, str(first), str(first + 100), "100", str(UUID(int=self.captures + 2))
        )
        path.write_text(json.dumps(codec.unstructure(value)))

    def header(self, path: Path) -> Header:
        """
        Read the deterministic fake header.

        Args:
            path (Path): Existing native file.

        Returns:
            Header: Typed file identity.
        """
        return codec.structure(json.loads(path.read_text()), Header)

    def restore(self, path: Path, header: Header, replace: bool) -> None:
        """
        Count native writes only after matching preflight evidence.

        Args:
            path (Path): Downloaded native file.
            header (Header): Expected identity.
            replace (bool): Explicit replacement approval.

        Returns:
            None: One set was applied.
        """
        assert replace and self.header(path) == header
        self.restores += 1

    def recover(self) -> None:
        """
        Count completed recoveries.

        Returns:
            None: The fake database becomes available.
        """
        self.recoveries += 1


class StoreFixture:
    """
    Model atomic checkpoint generations and immutable payload objects.
    """

    def __init__(self) -> None:
        """
        Initialize an empty generation-fenced store.

        """
        self.current = State()
        self.generation = 0
        self.manifests: dict[str, Manifest] = {}
        self.payloads: dict[str, bytes] = {}
        self.fail_upload = False
        self.fail_commit = False
        self.corrupt = False

    def state(self) -> tuple[State, int]:
        """
        Return the observed publication pointer.

        Returns:
            tuple[State, int]: Current immutable state and generation.
        """
        return self.current, self.generation

    def checkpoint(self, state: State, generation: int) -> int:
        """
        Fence writes and optionally fail the final commit.

        Args:
            state (State): Proposed pointer.
            generation (int): Expected generation.

        Returns:
            int: New generation.

        Raises:
            BackupError: The generation is stale or a commit failure is injected.
        """
        if generation != self.generation or (self.fail_commit and state.pending is None):
            raise BackupError("Injected checkpoint failure")
        self.current = state
        self.generation += 1
        return self.generation

    def manifest(self, key: str) -> Manifest:
        """
        Return one retained manifest.

        Args:
            key (str): Selected immutable key.

        Returns:
            Manifest: Previously published metadata.
        """
        return self.manifests[key]

    def publish(self, key: str, manifest: Manifest, path: Path, cancel: Event) -> None:
        """
        Model create-once archive publication and injected interruption.

        Args:
            key (str): Manifest object name.
            manifest (Manifest): Native metadata.
            path (Path): Persistent native file.
            cancel (Event): Cancellation request.

        Returns:
            None: Immutable objects are available.

        Raises:
            BackupError: Upload failure was injected.
        """
        if self.fail_upload:
            raise BackupError("Injected upload failure")
        assert not cancel.is_set()
        if key in self.manifests:
            assert self.manifests[key] == manifest and self.payloads[manifest.archive] == path.read_bytes()
        self.manifests[key] = manifest
        self.payloads[manifest.archive] = path.read_bytes()

    def extract(self, manifest: Manifest, path: Path, cancel: Event) -> None:
        """
        Extract an expected payload, optionally injecting archive corruption.

        Args:
            manifest (Manifest): Expected metadata.
            path (Path): Exclusive destination.
            cancel (Event): Shutdown request.

        Returns:
            None: The selected payload was verified.

        Raises:
            BackupError: Size or digest differs.
        """
        assert not cancel.is_set()
        payload = b"corrupt" if self.corrupt else self.payloads[manifest.archive]
        path.write_bytes(payload)
        if len(payload) != manifest.size or hashlib.sha256(payload).hexdigest() != manifest.sha256:
            raise BackupError("Injected archive corruption")


def settings(path: Path) -> BackupSettings:
    """
    Construct synthetic configuration without live dependency credentials.

    Args:
        path (Path): Test-owned persistent staging directory.

    Returns:
        BackupSettings: Validated synthetic input.
    """
    return BackupSettings.read(
        {
            "OUTSYSTEMS_BACKUP_BUCKET": "synthetic-archives",
            "SQL_SERVER": "synthetic.invalid",
            "SQL_PASSWORD": "synthetic-only",
            "OUTSYSTEMS_BACKUP_SPOOL": str(path),
        }
    )
