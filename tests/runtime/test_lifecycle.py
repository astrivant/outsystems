"""
Exercise actual SIGTERM cleanup while a client keeps its HTTP connection open.
"""

from __future__ import annotations

import http.client
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from threading import Event

import pytest
from outsystems import env


@pytest.mark.skipif(sys.platform == "win32", reason="The Python service images use POSIX lifecycle signals")
def test_api_sigterm_closes_owned_keepalive_and_worker_threads(tmp_path: Path) -> None:
    """
    Start the actual SDK-backed listener and retain a live keep-alive socket through shutdown.

    Args:
        tmp_path (Path): Isolated non-sensitive runtime diagnostic directory.

    Returns:
        None: SIGTERM drains the listener and exits successfully within the bounded deadline.
    """
    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        port = reservation.getsockname()[1]
    inherited = {key: value for key, value in env.items() if key in {"PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "SYSTEMROOT"}}
    selected = {
        **inherited,
        "SQL_SERVER": "localhost,1433",
        "SQL_PASSWORD": "synthetic-fixture-credential",
        "SQL_TRUST_SERVER_CERTIFICATE": "true",
        "KAFKA_BOOTSTRAP_SERVERS": "127.0.0.1:19092",
        "KAFKA_SECURITY_PROTOCOL": "PLAINTEXT",
        "OUTSYSTEMS_BIND_ADDRESS": "127.0.0.1",
        "PORT": str(port),
    }
    log = tmp_path / "runtime.log"
    client = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
    with log.open("wb") as output:
        process = subprocess.Popen([sys.executable, "-m", "outsystems.cli", "api"], env=selected, stdout=output, stderr=output)
        try:
            deadline = time.monotonic() + 12
            while True:
                try:
                    client.request("GET", "/healthz")
                    response = client.getresponse()
                    assert response.status == 200
                    response.read()
                    break
                except OSError:
                    client.close()
                    assert process.poll() is None, log.read_text()[-4000:]
                    assert time.monotonic() < deadline, log.read_text()[-4000:]
                    Event().wait(0.05)
            process.send_signal(signal.SIGTERM)
            assert process.wait(timeout=12) == 0, log.read_text()[-4000:]
        finally:
            client.close()
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)
    assert "Runtime stopped: role=api" in log.read_text()
