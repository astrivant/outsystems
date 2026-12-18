"""
Own native SQL backup sessions, checksums, cancellation and explicit file relocation.
"""

from __future__ import annotations

import hashlib
import json
import logging
from importlib.resources import files
from pathlib import Path
from threading import Event, Thread
from typing import TYPE_CHECKING, Literal

import mssql_python

from outsystems.backups.models import Header
from outsystems.exceptions import BackupError

if TYPE_CHECKING:
    from outsystems.backups.configuration import BackupSettings

LOGGER = logging.getLogger(__name__)


def source(name: str) -> str:
    """
    Load a fixed caller-selected SQL resource.

    Args:
        name (str): Repository-owned SQL filename.

    Returns:
        str: SQL text with parameter variables owned by the adapter.
    """
    return files("outsystems").joinpath("sql", "backups", name + ".sql").read_text()


class NativeSql:
    """
    Serialize recovery operations and release every cursor, cancellation thread and connection.
    """

    def __init__(self, settings: BackupSettings, cancel: Event) -> None:
        """
        Open an explicit administrator session and start its cooperative cancellation monitor.

        Args:
            settings (BackupSettings): Parsed SQL and spool configuration.
            cancel (Event): Main-thread shutdown request.


        Raises:
            mssql_python.Error: Connection or cursor setup failed; partial setup is closed.
        """
        self.settings = settings
        self.cancel = cancel
        self.connection = mssql_python.connect(settings.connection_string(), autocommit=True, timeout=30)
        try:
            self.connection.timeout = settings.timeout
            self.cursor = self.connection.cursor()
        except mssql_python.Error:
            self.connection.close()
            raise
        self.closed = Event()
        self.worker = Thread(target=self._watch, name="sql-backup-cancellation")
        self.worker.start()

    def _watch(self) -> None:
        """
        Cancel the owned synchronous cursor through the SDK's cross-thread API.

        Returns:
            None: Cancellation or normal session closure ends the monitor.
        """
        while not self.closed.wait(0.2):
            if self.cancel.is_set():
                try:
                    self.cursor.cancel()
                except mssql_python.Error as error:
                    LOGGER.warning("SQL cancellation returned: type=%s", type(error).__name__)
                return

    def close(self) -> None:
        """
        Join the monitor before releasing its cursor and session-level lock.

        Returns:
            None: All session resources have closed.
        """
        self.closed.set()
        self.worker.join()
        try:
            self.cursor.close()
        finally:
            self.connection.close()

    def execute(self, name: str, path: Path | None = None, kind: str = "full", extra: tuple[object, ...] = ()) -> None:
        """
        Execute one fixed SQL resource using bound values and drain status results.

        Args:
            name (str): Fixed SQL resource name.
            path (Path | None): Native spool file, or an unused empty value.
            kind (str): Native backup category.
            extra (tuple[object, ...]): Additional declared restore parameters.

        Returns:
            None: The statement completed or exposed its first result set.

        Raises:
            InterruptedError: Shutdown was requested before execution.
        """
        if self.cancel.is_set():
            raise InterruptedError("Recovery operation cancelled")
        parameters = (self.settings.database, str(path) if path else "", kind, *extra)
        prefix = source("parameters")
        if extra:
            prefix += source("restore-parameters")
        LOGGER.info("Native SQL step started: step=%s", name)
        self.cursor.execute(prefix + source(name), parameters)
        while self.cursor.description is None and self.cursor.nextset():
            pass
        LOGGER.info("Native SQL step completed: step=%s", name)

    def lock(self) -> None:
        """
        Acquire the shared dump/restore lock for this target database.

        Returns:
            None: Competing recovery sessions are excluded until close.
        """
        self.execute("lock")

    def capture(self, path: Path, kind: Literal["full", "log"]) -> None:
        """
        Create one native backup only after full-recovery admission.

        Args:
            path (Path): Reserved persistent file.
            kind (Literal["full", "log"]): Planned native backup type.

        Returns:
            None: SQL Server completed the checksummed backup.
        """
        self.execute("recovery")
        self.execute("backup", path, kind)

    def header(self, path: Path) -> Header:
        """
        Verify native backup checksums and decode exact recovery coordinates.

        Args:
            path (Path): Existing complete native backup.

        Returns:
            Header: Validated database, fork and LSN identity.

        Raises:
            BackupError: Native metadata is absent, damaged or lacks checksums.
        """
        self.execute("verify", path)
        self.execute("header", path)
        row = self.cursor.fetchone()
        if row is None or self.cursor.description is None:
            raise BackupError("Native backup header is absent")
        values: dict[str, object] = {column[0]: row[index] for index, column in enumerate(self.cursor.description)}
        if values.get("HasBackupChecksums") != 1 or values.get("IsDamaged") != 0 or values.get("Position") != 1:
            raise BackupError("Native backup checksum or media position is invalid")
        kind = values.get("BackupType")
        if kind not in (1, 2):
            raise BackupError("Only full and transaction-log backup sets are supported")
        result = Header(
            str(values["DatabaseName"]),
            str(values["FamilyGUID"]),
            str(values["RecoveryForkID"]),
            "full" if kind == 1 else "log",
            str(values["FirstLSN"]),
            str(values["LastLSN"]),
            str(values["CheckpointLSN"]),
            str(values["BackupSetGUID"]),
        )
        result.validate()
        return result

    def restore(self, path: Path, header: Header, replace: bool) -> None:
        """
        Restore one verified set with explicit target filenames and withheld recovery.

        Args:
            path (Path): Locally verified native backup.
            header (Header): Expected native identity.
            replace (bool): Explicit operator approval to replace an existing target.

        Returns:
            None: The target remains in RESTORING until the chain completes.

        Raises:
            BackupError: A source file uses an unsupported storage type.
        """
        mapping: list[dict[str, str]] = []
        if header.kind == "full":
            self.execute("filelist", path)
            if self.cursor.description is None:
                raise BackupError("Native file list is absent")
            columns = [item[0] for item in self.cursor.description]
            for row in self.cursor.fetchall():
                value: dict[str, object] = dict(zip(columns, row, strict=True))
                if value["Type"] not in ("D", "L"):
                    raise BackupError("Restore supports SQL data and log files")
                # A stable numeric file ID avoids reusing a source machine's physical paths.
                suffix = ".ldf" if value["Type"] == "L" else ".mdf"
                identity = int(str(value["FileId"]))
                target = hashlib.sha256(self.settings.database.encode()).hexdigest()[:24]
                mapping.append(
                    {"logical_name": str(value["LogicalName"]), "physical_name": f"/var/opt/mssql/data/restore-{target}-{identity}{suffix}"}
                )
        self.execute("restore", path, header.kind, (json.dumps(mapping), replace))

    def recover(self) -> None:
        """
        Complete recovery only after the validated final log was restored.

        Returns:
            None: SQL Server has returned the target to multi-user mode.
        """
        self.execute("recover")
