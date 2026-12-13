"""
Restore committed inserts, updates and deletes through actual SQL Server backup files.
"""

from __future__ import annotations

import logging
import secrets
import subprocess
import time
from contextlib import closing
from pathlib import Path
from threading import Event
from uuid import uuid4

import mssql_python
import pytest
from attrs import evolve
from outsystems import env
from outsystems.backups.manager import dump, restore
from outsystems.backups.sql import NativeSql

from tests.backups.support import StoreFixture, settings

LOGGER = logging.getLogger(__name__)
IMAGE = "mcr.microsoft.com/mssql/server@sha256:aa8b3d8c1fcfbc2613c30c9f47df4cdb83cca7d1af3793809be23d9268dc8aff"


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
    name = "sql-recovery-" + uuid4().hex[:12]
    spool = tmp_path / "spool"
    spool.mkdir(mode=0o777)
    spool.chmod(0o777)
    password = "Aa9!" + secrets.token_urlsafe(32)
    child = dict(env, MSSQL_SA_PASSWORD=password)
    configuration = evolve(settings(spool), password=password, trust_certificate=True, timeout=60)
    LOGGER.info("Disposable SQL recovery fixture starting")
    try:
        subprocess.run(
            [
                "docker",
                "run",
                "--detach",
                "--name",
                name,
                "--platform",
                "linux/amd64",
                "--cpus",
                "2",
                "--memory",
                "2g",
                "--env",
                "ACCEPT_EULA=Y",
                "--env",
                "MSSQL_PID=Developer",
                "--env",
                "MSSQL_SA_PASSWORD",
                "--publish",
                "127.0.0.1::1433",
                "--mount",
                f"type=bind,source={spool},target={spool}",
                IMAGE,
            ],
            check=True,
            env=child,
            stdout=subprocess.DEVNULL,
            timeout=180,
        )
        address = subprocess.check_output(["docker", "port", name, "1433/tcp"], text=True, timeout=15).strip()
        configuration = evolve(configuration, server="127.0.0.1," + address.rsplit(":", 1)[1])
        deadline = time.monotonic() + 120
        while True:
            try:
                with closing(mssql_python.connect(configuration.connection_string(), autocommit=True, timeout=3)) as connection:
                    connection.cursor().execute("SELECT 1").fetchone()
                break
            except mssql_python.Error:
                if time.monotonic() >= deadline:
                    pytest.fail("The disposable SQL instance failed its bounded readiness check")
                Event().wait(1)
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
    finally:
        subprocess.run(["docker", "rm", "--force", name], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
        LOGGER.info("Disposable SQL recovery fixture removed")
