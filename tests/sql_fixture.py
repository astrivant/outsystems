"""
Own disposable, resource-bounded SQL Server instances for opt-in native tests.
"""

from __future__ import annotations

import logging
import os
import re
import secrets
import subprocess
import sys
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
    if sys.platform == "win32":
        raise RuntimeError("Use the native Windows IIS fixture on Windows")
    # Give SQL a real passwd entry at the host UID so its home and native file ownership agree.
    uid = os.getuid() or 10001
    name = "sql-fixture-" + uuid4().hex[:12]
    spool.mkdir(mode=0o700, exist_ok=True)
    spool.chmod(0o700)
    if os.getuid() == 0:
        os.chown(spool, uid, -1)
    password = "Aa9!" + secrets.token_urlsafe(32)
    child = dict(env, MSSQL_SA_PASSWORD=password)
    LOGGER.info("Disposable SQL fixture starting: cpus=2 memory_gib=2")
    completed = False
    image = f"outsystems-sql-fixture:{uid}"
    try:
        run_image_build(image, uid)
        subprocess.run(
            [
                "docker",
                "run",
                "--detach",
                "--name",
                name,
                "--platform",
                "linux/amd64",
                "--user",
                f"{uid}:10001",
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
                image,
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
                state = subprocess.check_output(
                    ["docker", "inspect", "--format", "{{.State.Running}}", name], text=True, timeout=10
                ).strip()
                if state != "true":
                    raise RuntimeError("The SQL fixture exited before readiness") from None
                if time.monotonic() >= deadline:
                    raise RuntimeError("The SQL fixture missed its readiness deadline") from None
                Event().wait(1)
        yield fixture
        completed = True
    finally:
        if not completed:
            diagnostics(name)
        subprocess.run(["docker", "rm", "--force", name], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
        LOGGER.info("Disposable SQL fixture removed")


def diagnostics(name: str) -> None:
    """
    Preserve bounded startup failure evidence while excluding generated credentials and endpoints.

    Args:
        name (str): Exact disposable container owned by the fixture.

    Returns:
        None: Numeric state and filtered engine evidence were logged when available.
    """
    try:
        state = subprocess.run(
            ["docker", "inspect", "--format", "{{.State.Status}}/{{.State.ExitCode}}/{{.State.OOMKilled}}", name],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        LOGGER.error("Native SQL fixture state: %s", state.stdout.strip()[:100])
        result = subprocess.run(["docker", "logs", "--tail", "60", name], capture_output=True, text=True, timeout=10, check=False)
        for line in (result.stdout + result.stderr).splitlines():
            if re.search(r"password|pwd|token|secret|connection.?string", line, re.IGNORECASE):
                continue
            if re.search(r"error|failed|permission|denied|cannot|unable|fatal|directory|uid", line, re.IGNORECASE):
                clean = re.sub(r"(?:/[A-Za-z0-9_.-]+){2,}", "<path>", line)
                LOGGER.error("Native SQL engine: %s", clean[:400])
    except OSError, subprocess.TimeoutExpired:
        LOGGER.error("Native SQL fixture diagnostics unavailable")


def run_image_build(image: str, uid: int) -> None:
    """
    Give the pinned image a named non-root identity for the caller's file ownership.

    Args:
        image (str): Local-only cached fixture image tag.
        uid (int): Nonzero host UID, or the dedicated SQL UID for a root test runner.

    Returns:
        None: Docker built the fixture layer from its immutable upstream image.
    """
    context = Path(__file__).parent / "services/sql"
    subprocess.run(
        ["docker", "build", "--platform", "linux/amd64", "--build-arg", f"FIXTURE_UID={uid}", "--tag", image, str(context)],
        check=True,
        stdout=subprocess.DEVNULL,
        timeout=180,
    )
