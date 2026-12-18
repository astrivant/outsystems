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
from http import HTTPStatus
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
                    assert response.status == HTTPStatus.OK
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


def test_saturated_business_work_retains_real_http_status_and_metrics(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Hold every business permit while the actual Waitress runtime serves operational requests.

    Args:
        monkeypatch (pytest.MonkeyPatch): Test-owned publisher behavior.

    Returns:
        None: Inspection remains responsive, excess work is shed and all listener resources close.
    """
    from threading import Lock, Thread

    import httpx
    from outsystems.cache import DragonflyCache
    from outsystems.models import Order
    from outsystems.service import ApiBuilder, Status
    from waitress import wasyncore
    from waitress.server import BaseWSGIServer, create_server
    from waitress.task import ThreadedTaskDispatcher

    from tests.runtime.support import MemoryCache, MemoryPublisher, MemoryStore

    status = Status(business_limit=2)
    entered, release, stop = Event(), Event(), Event()
    lock = Lock()
    active = 0

    def publish(publisher: MemoryPublisher, order: Order) -> None:
        """
        Keep two acknowledged fixture units active until their test owner permits completion.

        Args:
            publisher (MemoryPublisher): Fixture broker owner.
            order (Order): Stable synthetic work.

        Returns:
            None: The controlled acknowledgment completed.
        """
        nonlocal active
        del publisher, order
        with lock:
            active += 1
            if active == status.business_limit:
                entered.set()
        assert release.wait(5)

    monkeypatch.setattr(MemoryPublisher, "publish", publish)
    app = ApiBuilder(MemoryStore(), MemoryPublisher(), DragonflyCache(MemoryCache(), 2), status).build()
    dispatcher = ThreadedTaskDispatcher()
    dispatcher.set_thread_count(status.http_threads)
    socket_map: dict[int, socket.socket] = {}
    server = create_server(app, host="127.0.0.1", port=0, map=socket_map, _dispatcher=dispatcher)
    assert isinstance(server, BaseWSGIServer)

    def listen() -> None:
        """
        Retain descriptor closure on the actual I/O owner through the complete test lifetime.

        Returns:
            None: The listener, sockets and every dispatcher worker have closed.
        """
        try:
            while not stop.is_set():
                wasyncore.loop(timeout=0.05, count=1, map=socket_map)
        finally:
            server.close()
            wasyncore.close_all(map=socket_map)
            dispatcher.shutdown(timeout=2)

    listener = Thread(target=listen, name="saturated-http-owner")
    listener.start()
    base_url = f"http://127.0.0.1:{server.getsockname()[1]}"
    results: list[int] = []
    with httpx.Client(base_url=base_url, timeout=3, trust_env=False) as client:

        def submit() -> None:
            """
            Occupy one business slot through the real transport.

            Returns:
                None: The completed response status is retained.
            """
            results.append(
                client.post(
                    "/demo/write/orders", json={"requestId": "8dd3130d-e6cf-488b-98e6-b4e65420ef34", "itemId": "airwave"}
                ).status_code
            )

        workers = [Thread(target=submit, name=f"business-work-{index}") for index in range(status.business_limit)]
        for worker in workers:
            worker.start()
        try:
            assert entered.wait(2)
            snapshot = client.get("/status")
            assert snapshot.status_code == HTTPStatus.OK
            assert snapshot.json()["inflight"] == status.business_limit
            assert b"outsystems_inflight 2.0" in client.get("/metrics").content
            assert (
                client.post(
                    "/demo/write/orders", json={"requestId": "8dd3130d-e6cf-488b-98e6-b4e65420ef34", "itemId": "airwave"}
                ).status_code
                == HTTPStatus.SERVICE_UNAVAILABLE
            )
        finally:
            release.set()
            for worker in workers:
                worker.join(timeout=3)
            stop.set()
            listener.join(timeout=3)
    assert results == [HTTPStatus.ACCEPTED, HTTPStatus.ACCEPTED]
    assert all(not worker.is_alive() for worker in workers)
    assert not listener.is_alive()
    assert not socket_map
    assert not dispatcher.threads
    assert status.snapshot()["inflight"] == 0


def test_repeated_interrupts_during_failed_startup_cleanup_retain_the_primary_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Keep signal ownership through client cleanup after an actual listener bind failure.

    Args:
        monkeypatch (pytest.MonkeyPatch): Fixture-owned publisher cleanup boundary.

    Returns:
        None: Repeated interrupts stay cooperative, the bind error survives and the prior handler is restored last.
    """
    from types import FrameType

    from outsystems.cli import serve
    from outsystems.configuration import Settings
    from outsystems.kafka import KafkaPublisher

    escaped: list[int] = []
    closed: list[bool] = []

    def inherited(signum: int, frame: FrameType | None) -> None:
        """
        Record a signal escaping the runtime's cleanup owner.

        Args:
            signum (int): Delivered interrupt.
            frame (FrameType | None): Interpreter-owned signal frame.

        Returns:
            None: The unexpected delivery is recorded without interrupting the fixture owner.
        """
        del frame
        escaped.append(signum)

    def close(publisher: KafkaPublisher) -> None:
        """
        Deliver two real process signals while the owned dependency is closing.

        Args:
            publisher (KafkaPublisher): Runtime-owned broker adapter.

        Returns:
            None: Cooperative cleanup continued after both interrupts.
        """
        del publisher
        signal.raise_signal(signal.SIGINT)
        signal.raise_signal(signal.SIGINT)
        closed.append(True)

    previous = signal.signal(signal.SIGINT, inherited)
    monkeypatch.setattr(KafkaPublisher, "close", close)
    try:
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
        assert closed == [True]
        assert escaped == []
        assert signal.getsignal(signal.SIGINT) is inherited
    finally:
        signal.signal(signal.SIGINT, previous)
