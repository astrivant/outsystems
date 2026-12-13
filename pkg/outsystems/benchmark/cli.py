"""
Expose manual load-profile execution with an owned metrics listener and cooperative shutdown.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import signal
from pathlib import Path
from threading import Event
from typing import TYPE_CHECKING

from prometheus_client import start_http_server

from outsystems.benchmark.metrics import Measurements
from outsystems.benchmark.models import read_profile, scaled

if TYPE_CHECKING:
    from collections.abc import Mapping
    from types import FrameType

LOGGER = logging.getLogger(__name__)


def configure(parser: argparse.ArgumentParser) -> None:
    """
    Register benchmark arguments without opening listeners or reading configuration.

    Args:
        parser (argparse.ArgumentParser): Existing root CLI child parser.

    Returns:
        None: Plan and run entrypoints share one explicit profile contract.
    """
    parser.add_argument("action", choices=("plan", "run"))
    parser.add_argument("--profile", type=Path, required=True)
    parser.add_argument("--capacity", type=int, default=1)
    parser.add_argument("--controller", choices=("pid", "static"), default="pid")
    parser.add_argument("--client", choices=("async", "threads"), default="async")
    parser.add_argument("--capacity-unit", choices=("replicas", "cpu-cores", "memory-gib", "nodes"), default="replicas")
    parser.add_argument("--trial", type=int, default=1)
    parser.add_argument("--study-id", default="local-study")
    parser.add_argument("--target", choices=("gateway", "iis", "api"), default="gateway")
    parser.add_argument("--seed", type=int, default=20261213)
    parser.add_argument("--report", type=Path, default=None)
    parser.add_argument("--deadline-seconds", type=int, default=900)
    parser.add_argument("--warmup-seconds", type=int, default=30)
    parser.add_argument("--hold-seconds", type=int, default=45)


def dispatch(args: argparse.Namespace, source: Mapping[str, str]) -> None:
    """
    Validate before network admission and preserve nonzero failed-study exits.

    Args:
        args (argparse.Namespace): Parsed explicit experiment inputs.
        source (Mapping[str, str]): Owning package environment snapshot.

    Returns:
        None: The plan was printed or a complete accepted study was exported.

    Raises:
        ValueError: Inputs exceed bounds or a profile lacks capacity/write configuration.
        RuntimeError: Acceptance, scrape evidence or scaling validity fails.
        InterruptedError: Shutdown arrives before traffic admission.
    """
    import json

    from outsystems.benchmark.query import capacity_reader
    from outsystems.benchmark.runtime import reserve_report, run, write_report

    profile = read_profile(args.profile)
    phases = [scaled(stage, profile.kind, args.capacity) for stage in profile.stages]
    if args.action == "plan":
        from outsystems.benchmark.models import codec

        print(
            json.dumps(
                {"profile_sha": profile.digest(), "kind": profile.kind, "capacity": args.capacity, "stages": codec.unstructure(phases)},
                indent=2,
            )
        )
        return
    if not 0 <= args.hold_seconds <= 120 or not 0 <= args.warmup_seconds <= 120 or not 1 <= args.deadline_seconds <= 7200:
        raise ValueError("Metrics retention requires a bounded 0-120 second interval")
    metrics = Measurements(
        profile,
        args.capacity,
        args.controller,
        args.trial,
        args.study_id,
        args.target,
        args.client,
        args.capacity_unit,
        args.seed,
        source.get("OUTSYSTEMS_STACK", "outsystems"),
    )
    logging.getLogger("outsystems_client").setLevel(logging.WARNING)
    if args.report is None:
        args.report = (
            Path("/tmp/benchmark")
            / f"{args.study_id}-{profile.name}-{args.capacity}-{args.controller}-{args.client}-{args.trial}-{args.seed}.json"
        )
    reserve_report(args.report)
    stop = Event()

    def shutdown(signum: int, frame: FrameType | None) -> None:
        """
        Stop new load admission while bounded active work drains.

        Args:
            signum (int): Main-thread termination signal.
            frame (FrameType | None): Interpreter-owned signal frame.

        Returns:
            None: Cooperative shutdown is requested.
        """
        del frame
        LOGGER.info("Load shutdown requested: signal=%s", signum)
        stop.set()

    previous = {signum: signal.signal(signum, shutdown) for signum in (signal.SIGINT, signal.SIGTERM)}
    reader = None
    server = None
    thread = None
    try:
        reader = capacity_reader(source, profile.kind in {"strong", "weak"})
        server, thread = start_http_server(
            int(source.get("OUTSYSTEMS_BENCHMARK_PORT", "9090")),
            addr=source.get("OUTSYSTEMS_BENCHMARK_BIND_ADDRESS", "0.0.0.0"),
            registry=metrics.registry,
        )

        LOGGER.info("Priming study metric counters before traffic: seconds=%s", args.warmup_seconds)
        if stop.wait(args.warmup_seconds):
            raise InterruptedError("Study cancelled before traffic admission")
        if reader is not None and source.get("POD_NAME") and source.get("POD_NAMESPACE"):
            selector = f"namespace={json.dumps(source['POD_NAMESPACE'])},pod={json.dumps(source['POD_NAME'])}"
            if reader.read_query(f"max(outsystems_benchmark_export_ready{{{selector}}})") != 1:
                LOGGER.error("Benchmark exporter lacks Prometheus scrape evidence; check PodMonitor selection and network access")
                raise RuntimeError("Exporter observation failed before traffic admission")

        async def bounded() -> dict[str, object]:
            """
            Apply a wall-clock study limit while preserving owned transport drain.

            Returns:
                dict[str, object]: Complete receipt before the study limit.
            """
            async with asyncio.timeout(args.deadline_seconds):
                return await run(profile, args.capacity, metrics, source, stop, reader, args.client, args.seed)

        report = asyncio.run(bounded())
        write_report(args.report, report)
        LOGGER.info("Load receipt written: profile=%s capacity=%s", profile.name, args.capacity)
        stop.wait(args.hold_seconds)
        stages = report["stages"]
        if not isinstance(stages, list) or any(not isinstance(s, dict) or not s["slo_pass"] or not s["valid_scaling"] for s in stages):
            raise RuntimeError("The load profile failed acceptance; the complete receipt is retained")
    finally:
        if server is not None:
            server.shutdown()
            server.server_close()
        if thread is not None:
            thread.join(timeout=10)
        if reader is not None:
            reader.close()
        for signum, handler in previous.items():
            signal.signal(signum, handler)
        LOGGER.info("Load listener and clients closed")
