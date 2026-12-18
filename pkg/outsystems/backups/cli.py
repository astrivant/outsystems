"""
Compose database recovery commands without loading SQL or cloud clients during help.
"""

from __future__ import annotations

import argparse
import json
import logging
import signal
from contextlib import closing
from threading import Event, Thread
from typing import TYPE_CHECKING

from outsystems.exceptions import BackupError

if TYPE_CHECKING:
    from collections.abc import Mapping
    from types import FrameType

LOGGER = logging.getLogger(__name__)


def configure(parser: argparse.ArgumentParser) -> None:
    """
    Mount lazy database dump, inspect and restore leaves.

    Args:
        parser (argparse.ArgumentParser): Parent database parser.

    Returns:
        None: Explicit child commands and confirmations are registered.
    """
    commands = parser.add_subparsers(dest="database_action", required=True)
    commands.add_parser("dump", help="Publish or resume the next full/log archive")
    prepare = commands.add_parser("prepare", help="Explicitly enable FULL recovery for an existing database")
    prepare.add_argument("--confirm-database", required=True)
    inspect = commands.add_parser("inspect", help="Validate a selected immutable recovery chain")
    inspect.add_argument("--manifest", required=True)
    restore = commands.add_parser("restore", help="Replace an explicitly confirmed, quiesced target")
    restore.add_argument("--manifest", required=True)
    restore.add_argument("--confirm-database", required=True)
    restore.add_argument("--replace-existing", action="store_true")


def run(args: argparse.Namespace, source: Mapping[str, str]) -> None:
    """
    Resolve configuration once and own every dependency and shutdown resource.

    Args:
        args (argparse.Namespace): Selected database leaf and explicit approvals.
        source (Mapping[str, str]): Package-owned process environment snapshot.

    Returns:
        None: The selected operation completed with bounded JSON on stdout.

    Raises:
        BackupError: The selected SQL or storage operation failed.
    """
    from outsystems.backups.configuration import BackupSettings
    from outsystems.backups.manager import chain, dump, restore
    from outsystems.backups.sql import NativeSql
    from outsystems.backups.storage import GcsStore, require_bounded_metadata

    settings = BackupSettings.read(source, args.database_action)
    if args.database_action != "prepare":
        try:
            require_bounded_metadata()
        except BackupError:
            LOGGER.error("Set DISABLE_GCS_PYTHON_CLIENT_OTEL_BUCKET_METADATA=true before database archive commands")
            raise
    cancel = Event()

    def stop(signum: int, frame: FrameType | None) -> None:
        """
        Request cooperative SQL and transfer cancellation from the signal owner.

        Args:
            signum (int): Received lifecycle signal.
            frame (FrameType | None): Interpreter-owned frame.

        Returns:
            None: The active SDK adapters observe cancellation.
        """
        del frame
        LOGGER.info("Database operation shutdown requested: signal=%s", signum)
        cancel.set()

    previous = {value: signal.signal(value, stop) for value in (signal.SIGTERM, signal.SIGINT)}
    LOGGER.info("Database operation started: action=%s", args.database_action)
    finished = Event()
    errors: list[str] = []
    output: list[str] = []

    def operate() -> None:
        """
        Own blocking SDK calls in one worker while the main thread receives signals.

        Returns:
            None: Dependencies have closed and a bounded result or error type is available.

        Raises:
            ValueError: Preparation confirmation differs; the worker records the failure.
        """
        try:
            if args.database_action == "prepare":
                if args.confirm_database != settings.database:
                    raise ValueError("Recovery preparation requires the exact target database")
                with closing(NativeSql(settings, cancel)) as sql:
                    sql.lock()
                    sql.execute("prepare")
                    output.append(json.dumps({"full_recovery": True}))
            else:
                store = GcsStore(settings.bucket, settings.prefix)
                try:
                    if args.database_action == "inspect":
                        output.append(json.dumps({"sets": len(chain(store, args.manifest))}))
                    else:
                        with closing(NativeSql(settings, cancel)) as sql:
                            if args.database_action == "dump":
                                output.append(json.dumps({"manifest": dump(settings, sql, store, cancel)}))
                            else:
                                count = restore(settings, sql, store, args.manifest, args.confirm_database, args.replace_existing, cancel)
                                output.append(json.dumps({"restored_sets": count}))
                finally:
                    store.client.close()
        except Exception as error:
            # This CLI worker boundary fences vendor payloads and preserves failure through the main exit path.
            errors.append(type(error).__name__)
        finally:
            finished.set()

    worker = Thread(target=operate, name="database-recovery")
    worker.start()
    try:
        while not finished.wait(0.2):
            pass
    finally:
        cancel.set()
        worker.join()
        for signum, handler in previous.items():
            signal.signal(signum, handler)
    if errors:
        LOGGER.error("Database operation failed: type=%s", errors[0])
        raise BackupError("Database recovery operation failed")
    print(output[0])
    LOGGER.info("Database operation completed: action=%s", args.database_action)
