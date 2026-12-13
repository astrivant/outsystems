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


@pytest.mark.skipif(sys.platform == "win32", reason="The Python service images use POSIX lifecycle signals")
def test_occupied_listener_closes_dispatcher_clients_and_preserves_signal_handlers(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Force a real socket bind failure after the service has created transport clients.

    Args:
        monkeypatch (pytest.MonkeyPatch): Replace client closure with observable ownership hooks.

    Returns:
        None: Setup failure closes both clients, removes Waitress threads and retains handlers.
    """
    from threading import enumerate as threads

    from outsystems.cache import DragonflyCache
    from outsystems.cli import serve
    from outsystems.configuration import Settings
    from outsystems.kafka import KafkaPublisher
    from waitress.task import ThreadedTaskDispatcher

    closed: list[str] = []
    dispatchers: list[ThreadedTaskDispatcher] = []
    original = ThreadedTaskDispatcher.set_thread_count

    def track_dispatcher(dispatcher: ThreadedTaskDispatcher, count: int) -> None:
        """
        Capture the actual owned worker pool while retaining Waitress behavior.

        Args:
            dispatcher (ThreadedTaskDispatcher): Actual service-owned pool.
            count (int): Requested live thread count.

        Returns:
            None: Worker count was applied.
        """
        dispatchers.append(dispatcher)
        original(dispatcher, count)

    monkeypatch.setattr(DragonflyCache, "close", lambda self: closed.append("cache"))
    monkeypatch.setattr(KafkaPublisher, "close", lambda self: closed.append("publisher"))
    monkeypatch.setattr(ThreadedTaskDispatcher, "set_thread_count", track_dispatcher)
    before = {item.ident for item in threads()}
    handlers = {signum: signal.getsignal(signum) for signum in (signal.SIGTERM, signal.SIGINT)}
    with socket.socket() as occupied:
        occupied.bind(("127.0.0.1", 0))
        occupied.listen()
        settings = Settings(
            "localhost,1433",
            "synthetic-fixture",
            "relay_read",
            "127.0.0.1:19092",
            kafka_security="PLAINTEXT",
            bind_address="127.0.0.1",
            port=occupied.getsockname()[1],
        )
        with pytest.raises(OSError):
            serve("api", settings)
    assert closed == ["publisher", "cache"]
    assert dispatchers and all(len(item.threads) == 0 for item in dispatchers)
    assert {item.ident for item in threads()} == before
    assert all(signal.getsignal(signum) == previous for signum, previous in handlers.items())
