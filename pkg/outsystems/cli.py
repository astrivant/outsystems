"""
Launch the queued HTTP API, collector or explicitly requested SQL bootstrap.
"""

from __future__ import annotations

import argparse
import logging
import signal
from contextlib import ExitStack
from socket import socket
from threading import Thread
from typing import TYPE_CHECKING, Literal

from outsystems import env
from outsystems.configuration import Settings

if TYPE_CHECKING:
    from types import FrameType

LOGGER = logging.getLogger(__name__)


def serve(role: Literal["api", "consumer"], settings: Settings) -> None:
    """
    Own listener shutdown, producer drain and all non-daemon threads.

    Args:
        role (Literal["api", "consumer"]): API or collector execution path.
        settings (Settings): Parsed process inputs.

    Returns:
        None: Owned work and transport resources have closed.

    Raises:
        DependencyUnavailable: The collector terminates after a dependency failure.
    """
    from waitress import wasyncore
    from waitress.server import create_server
    from waitress.task import ThreadedTaskDispatcher

    from outsystems.cache import DragonflyCache
    from outsystems.collector import Collector
    from outsystems.database import SqlStore
    from outsystems.exceptions import DependencyUnavailable
    from outsystems.kafka import KafkaPublisher
    from outsystems.service import ApiBuilder, Status

    status = Status(business_limit=settings.threads)
    status.traffic.service = "api" if role == "api" else "collector"
    status.traffic.stack = settings.stack
    store = SqlStore(settings)
    socket_map: dict[int, socket] = {}

    def stop(signum: int, frame: FrameType | None) -> None:
        """
        Withdraw admission from the main signal thread.

        Args:
            signum (int): Received lifecycle signal.
            frame (FrameType | None): Interpreter-owned signal frame.

        Returns:
            None: Owned shutdown is requested exactly once.
        """
        del frame
        LOGGER.info("Runtime shutdown requested: signal=%s", signum)
        status.stop.set()

    def collect() -> None:
        """
        Fence thread failures into the owned shutdown and process exit paths.

        Returns:
            None: The collector has released its consumer.
        """
        try:
            Collector(settings, store, publisher, cache, status).run()
        except Exception as error:
            # This thread boundary must wake listener shutdown for unexpected SDK failures too.
            LOGGER.error("Collector thread failed: type=%s", type(error).__name__)
            status.failed = True
        finally:
            status.stop.set()

    # Register each resource immediately so later initialization failures unwind their predecessors.
    with ExitStack() as ownership:
        # Install handlers before resources; LIFO cleanup restores them after every owned drain.
        for signum in (signal.SIGTERM, signal.SIGINT):
            previous = signal.signal(signum, stop)
            ownership.callback(signal.signal, signum, previous)
        cache = DragonflyCache.create(settings, status.traffic)
        ownership.callback(cache.close)
        publisher = KafkaPublisher(settings)
        ownership.callback(publisher.close)
        dispatcher = ThreadedTaskDispatcher()

        def pending_requests() -> int:
            """
            Snapshot the pinned dispatcher's owned queue under its existing lock.

            Returns:
                int: Pending HTTP tasks excluding tasks already acquired by workers.
            """
            with dispatcher.lock:
                return len(dispatcher.queue)

        status.queue_depth = pending_requests
        ownership.callback(dispatcher.shutdown, timeout=10)
        ownership.callback(wasyncore.close_all, map=socket_map)
        try:
            dispatcher.set_thread_count(status.http_threads)
            # Supplying our pinned Waitress dispatcher also covers failure during listener binding.
            server = create_server(
                ApiBuilder(store, publisher, cache, status).build(role == "api"),
                map=socket_map,
                _dispatcher=dispatcher,
                host=settings.bind_address,
                port=settings.port,
                threads=status.http_threads,
                channel_timeout=15,
                max_request_body_size=8192,
            )
            ownership.callback(server.close)
            worker = Thread(target=collect, name="outsystems-collector") if role == "consumer" else None
            if worker is not None:
                worker.start()
                ownership.callback(worker.join)
            LOGGER.info(
                "HTTP listener started: role=%s port=%s business_threads=%s operational_threads=1", role, settings.port, settings.threads
            )
            # One bounded SDK poll returns signal and collector failures to the I/O owner.
            while not status.stop.is_set():
                wasyncore.loop(timeout=1, count=1, map=socket_map)
        finally:
            status.stop.set()
    LOGGER.info("Runtime stopped: role=%s", role)

    if status.failed:
        raise DependencyUnavailable("The collector terminated before successful shutdown")


def main() -> None:
    """
    Parse a thin runtime command and keep SDK diagnostics bounded.

    Returns:
        None: The selected lifecycle completed; failures preserve a nonzero exit.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="role", required=True)
    for role in ("api", "consumer", "bootstrap"):
        leaf = commands.add_parser(role)
        leaf.add_argument("--debug", action="store_true", default=argparse.SUPPRESS)
    from outsystems.backups.cli import configure

    configure(commands.add_parser("database", help="Incremental database archives and explicit restores"))
    benchmark = commands.add_parser("benchmark", help="Bounded load profiles and observed scaling studies")
    from outsystems.benchmark.cli import configure as configure_benchmark

    configure_benchmark(benchmark)
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.DEBUG if args.debug else logging.INFO, format="%(levelname)s %(message)s")
    # The runtime owns bounded diagnostics; vendor payload logging stays outside this surface.
    for name in ("mssql_python", "google", "urllib3", "httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.CRITICAL)
    try:
        if args.role == "benchmark":
            from outsystems.benchmark.cli import dispatch

            dispatch(args, env)
            return
        if args.role == "database":
            from outsystems.backups.cli import run

            run(args, env)
            return
        settings = Settings.read(env, args.role)
        if args.role == "bootstrap":
            from outsystems.database import SqlStore

            LOGGER.info("SQL bootstrap started")
            SqlStore(settings).bootstrap(env)
            LOGGER.info("SQL bootstrap completed")
        else:
            serve(args.role, settings)
    except (ValueError, OSError, RuntimeError) as error:
        LOGGER.error("Runtime failed: type=%s", type(error).__name__)
        parser.exit(1)


if __name__ == "__main__":
    main()
