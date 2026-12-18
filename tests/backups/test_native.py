"""
Restore committed inserts, updates and deletes through actual SQL Server backup files.
"""

from __future__ import annotations

import logging
from contextlib import closing
from pathlib import Path
from threading import Event

import pytest
from attrs import evolve
from outsystems.backups.manager import dump, restore
from outsystems.backups.sql import NativeSql

from tests.backups.support import StoreFixture, settings
from tests.sql_fixture import instance

LOGGER = logging.getLogger(__name__)


def test_real_sql_full_and_log_restore(tmp_path: Path, pytestconfig: pytest.Config) -> None:
    """
    Own a disposable native SQL instance and prove the complete recovery sequence.

    Args:
        tmp_path (Path): Shared test-owned staging mounted at the same absolute path.
        pytestconfig (pytest.Config): Explicit native execution opt-in.

    Returns:
        None: A full backup and two log increments reproduce the final committed table.
    """
    if not pytestconfig.getoption("native_sql"):
        pytest.skip("Use --native-sql on a Docker host with Linux/amd64 SQL support")
    with instance(tmp_path / "spool") as fixture:
        configuration = evolve(
            settings(tmp_path / "spool"), server=fixture.server, password=fixture.password, trust_certificate=True, timeout=60
        )
        store, cancel = StoreFixture(), Event()
        with closing(NativeSql(configuration, cancel)) as sql:
            sql.cursor.execute("CREATE DATABASE outsystems")
            sql.execute("prepare")
            sql.cursor.execute(
                "USE outsystems; CREATE TABLE dbo.recovery_probe (id int PRIMARY KEY, value int); "
                "INSERT dbo.recovery_probe VALUES (1,10),(2,20)"
            )
            sql.cursor.execute("USE master")
            dump(configuration, sql, store, cancel)
            sql.cursor.execute(
                "UPDATE outsystems.dbo.recovery_probe SET value=11 WHERE id=1; DELETE outsystems.dbo.recovery_probe WHERE id=2"
            )
            dump(configuration, sql, store, cancel)
            sql.cursor.execute("INSERT outsystems.dbo.recovery_probe VALUES (3,30)")
            selected = dump(configuration, sql, store, cancel)
        target = evolve(configuration, database="recovered")
        with closing(NativeSql(target, cancel)) as sql:
            assert restore(target, sql, store, selected, "recovered", True, cancel) == 3
            sql.cursor.execute("SELECT id, value FROM recovered.dbo.recovery_probe ORDER BY id")
            assert [tuple(row) for row in sql.cursor.fetchall()] == [(1, 11), (3, 30)]
        LOGGER.info("Native full/log recovery accepted: sets=3 committed_rows=2")
