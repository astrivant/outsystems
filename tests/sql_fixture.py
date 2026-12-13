"""
Own disposable, resource-bounded SQL Server instances for opt-in native tests.
"""

from __future__ import annotations

import logging
import secrets
import subprocess
import time
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from threading import Event
from uuid import uuid4

import mssql_python
from attrs import frozen
from outsystems import env

LOGGER = logging.getLogger(__name__)
IMAGE = "mcr.microsoft.com/mssql/server@sha256:aa8b3d8c1fcfbc2613c30c9f47df4cdb83cca7d1af3793809be23d9268dc8aff"


@frozen(repr=False)
class SqlFixture:
    """
    Retain fixture connection inputs in memory.

    Attributes:
        server (str): Loopback listener and dynamically allocated port.
        password (str): Ephemeral administrative credential, excluded from representation.
    """

    server: str
    password: str

    def connect(self, database: str = "master") -> mssql_python.Connection:
        """
        Open one caller-owned fixture session using explicit fixture certificate trust.

        Args:
            database (str): Test-selected database name.

        Returns:
            mssql_python.Connection: Autocommit session requiring closure.
        """
        return mssql_python.connect(
            f"Server={self.server};Database={database};UID=sa;PWD={self.password};Encrypt=yes;TrustServerCertificate=yes",
            autocommit=True,
            timeout=3,
        )


@contextmanager
def instance(spool: Path) -> Iterator[SqlFixture]:
    """
    Start a bounded SQL fixture and remove it on success, failure or interruption.

    Args:
        spool (Path): Test-owned directory mounted at the same absolute path for backup tests.

    Yields:
        SqlFixture: Ready native SQL service with ephemeral credentials.

    Raises:
        RuntimeError: The disposable server misses its bounded readiness deadline.
    """
    name = "sql-fixture-" + uuid4().hex[:12]
    spool.mkdir(mode=0o777, exist_ok=True)
    spool.chmod(0o777)
    password = "Aa9!" + secrets.token_urlsafe(32)
    child = dict(env, MSSQL_SA_PASSWORD=password)
    LOGGER.info("Disposable SQL fixture starting: cpus=2 memory_gib=2")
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
        fixture = SqlFixture("127.0.0.1," + address.rsplit(":", 1)[1], password)
        deadline = time.monotonic() + 120
        while True:
            try:
                with closing(fixture.connect()) as connection:
                    connection.cursor().execute("SELECT 1").fetchone()
                break
            except mssql_python.Error:
                if time.monotonic() >= deadline:
                    raise RuntimeError("The SQL fixture missed its readiness deadline") from None
                Event().wait(1)
        yield fixture
    finally:
        subprocess.run(["docker", "rm", "--force", name], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
        LOGGER.info("Disposable SQL fixture removed")
