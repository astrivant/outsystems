"""
Compose public clients, observed capacity and immutable aggregate run reports.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from time import time
from uuid import uuid4

from attrs import evolve
from outsystems_client import AsyncClient, Client, Configuration

from outsystems.benchmark.execution import execute, perform, perform_async, quantile, work_identity
from outsystems.benchmark.metrics import Measurements
from outsystems.benchmark.models import Profile, scaled
from outsystems.benchmark.query import CapacityReader

LOGGER = logging.getLogger(__name__)


async def sample_capacity(reader: CapacityReader | None, observed: list[float | None], done: asyncio.Event) -> None:
    """
    Retain capacity observations throughout a phase and once after it drains.

    Args:
        reader (CapacityReader | None): Owned external query client, otherwise absent evidence.
        observed (list[float | None]): Owned phase observations including missing results.
        done (asyncio.Event): Phase completion signal.

    Returns:
        None: The final observation has been retained.
    """
    while True:
        if reader is not None:
            observed.append(await asyncio.to_thread(reader.read))
        if done.is_set():
            return
        try:
            await asyncio.wait_for(done.wait(), timeout=5)
        except TimeoutError:
            pass


async def run(
    profile: Profile,
    capacity: int,
    metrics: Measurements,
    source: Mapping[str, str],
    stop: Event,
    reader: CapacityReader | None,
    style: str,
    seed: int,
) -> dict[str, object]:
    """
    Execute finite stages while sampling the declared capacity throughout each phase.

    Args:
        profile (Profile): Validated study profile.
        capacity (int): Explicit capacity coordinate.
        metrics (Measurements): Caller-owned live export registry.
        source (Mapping[str, str]): Central environment snapshot with private API configuration.
        stop (Event): Cooperative signal boundary.
        reader (CapacityReader | None): Explicit capacity evidence source.
        style (str): Async or threaded public-client implementation.
        seed (int): Reproducible workload-shape seed.

    Returns:
        dict[str, object]: Aggregate payload-free run receipt; capacity drift invalidates scaling evidence.

    Raises:
        ValueError: Work budgets, write permission, transport mode or inventory are invalid.
        InterruptedError: Shutdown stops admission and drains the owned client work.
    """
    if style not in {"async", "threads"}:
        raise ValueError("Select async or threads client execution")
    phases = tuple(scaled(s, profile.kind, capacity) for s in profile.stages)
    if sum(s.requests for s in phases) > 100000:
        raise ValueError("A complete transformed study exceeds one hundred thousand work units")
    if any(s.read_fraction < 1 for s in phases) and source.get("OUTSYSTEMS_LOAD_ALLOW_WRITES") != "true":
        raise ValueError("Write profiles require explicit isolated-fixture permission")
    configuration = evolve(Configuration.read(source), attempts=1, connections=max(s.concurrency for s in phases))
    identity = uuid4()
    summaries: list[dict[str, object]] = []
    # Both pools are closed after every active operation has drained, including thread futures.
    with (
        Client(configuration, observe=metrics.observe) as synchronous,
        ThreadPoolExecutor(max_workers=max(s.concurrency for s in phases), thread_name_prefix="load-http") as executor,
    ):
        async with AsyncClient(configuration, observe=metrics.observe) as asynchronous:
            catalog = await asynchronous.catalog(fresh=True)
            if not catalog:
                raise ValueError("A load study requires a nonempty catalog")
            items = tuple(row.id for row in catalog)
            for phase_index, stage in enumerate(phases):
                metrics.stage = stage.name
                observed: list[float | None] = [await asyncio.to_thread(reader.read)] if reader is not None else []
                sampling_done = asyncio.Event()

                async def invoke(
                    index: int,
                    read: bool,
                    stage_name: str = stage.name,
                    fresh_reads: bool = stage.fresh_reads,
                    orders: bool = stage.write_kind == "orders",
                ) -> str:
                    """
                    Reuse exactly the same public work semantics across the two client styles.

                    Args:
                        index (int): Stable coordinate in the current stage.
                        read (bool): Explicit read/write selection.
                        stage_name (str): Phase identity captured before scheduling.
                        fresh_reads (bool): Cache/SQL selection captured with the phase.
                        orders (bool): Write semantics captured before scheduling.

                    Returns:
                        str: Terminal business or delivery outcome.
                    """
                    work_id = work_identity(identity, stage_name, index)
                    item = items[index % len(items)]
                    if style == "threads":
                        return await asyncio.get_running_loop().run_in_executor(
                            executor, perform, synchronous, item, work_id, read, fresh_reads, orders
                        )
                    return await perform_async(asynchronous, item, work_id, read, fresh_reads, orders)

                LOGGER.info(
                    "Load stage started: profile=%s stage=%s capacity=%s units=%s style=%s",
                    profile.name,
                    stage.name,
                    capacity,
                    stage.requests,
                    style,
                )
                started_at = time()
                sampler = asyncio.create_task(sample_capacity(reader, observed, sampling_done))
                try:
                    rows, seconds = await execute(stage, invoke, stop, seed + phase_index, metrics.record)
                except InterruptedError:
                    raise InterruptedError("The study stopped after owned operations drained") from None
                finally:
                    sampling_done.set()
                    await sampler
                counts = {name: sum(row.state == name for row in rows) for name in ("read", "complete", "rejected", "failed", "shed")}
                p95 = quantile([row.seconds for row in rows if row.state != "shed"], 0.95)
                valid = bool(observed) and all(value is not None and abs(value - capacity) < 0.001 for value in observed)
                if profile.kind == "elastic":
                    valid = True
                valid = valid and metrics.controllers == {metrics.labels["controller"]} and metrics.budget_violations == 0
                accepted = (
                    (counts["failed"] + counts["rejected"] + counts["shed"]) / len(rows) <= profile.max_failure_fraction
                    and p95 is not None
                    and p95 <= profile.max_p95_seconds
                )
                labels = {**metrics.labels, "stage": stage.name}
                metrics.capacity.labels(**labels).set(capacity)
                metrics.seconds.labels(**labels).set(seconds)
                metrics.valid.labels(**labels).set(int(valid))
                metrics.passed.labels(**labels).set(int(accepted))
                if p95 is not None:
                    metrics.p95.labels(**labels).set(p95)
                for outcome, count in counts.items():
                    metrics.units.labels(**labels, outcome=outcome).set(count)
                summaries.append(
                    {
                        "stage": stage.name,
                        "started_at_unix": started_at,
                        "ended_at_unix": time(),
                        "scheduled": stage.requests,
                        "seconds": seconds,
                        "p95_seconds": p95,
                        "counts": counts,
                        "sampled_capacity": observed,
                        "valid_scaling": valid,
                        "slo_pass": accepted,
                    }
                )
                LOGGER.info(
                    "Load stage completed: stage=%s failed=%s shed=%s scaling_valid=%s slo_pass=%s",
                    stage.name,
                    counts["failed"],
                    counts["shed"],
                    valid,
                    accepted,
                )
    return {
        "version": 1,
        "run_id": str(identity),
        "profile_sha": profile.digest(),
        "profile": profile.name,
        "kind": profile.kind,
        "capacity": capacity,
        "comparison": dict(metrics.labels),
        "client": style,
        "seed": seed,
        "stages": summaries,
    }


def write_report(path: Path, report: dict[str, object]) -> None:
    """
    Atomically replace the explicitly selected aggregate report without serializing private endpoints.

    Args:
        path (Path): Owned report destination, usually a mounted PVC.
        report (dict[str, object]): Payload-free completed run receipt.

    Returns:
        None: The complete report is present at its requested destination.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(report, indent=2) + "\n")
    temporary.replace(path)


def reserve_report(path: Path) -> None:
    """
    Reserve one study coordinate before traffic admission and retain its ownership marker.

    Args:
        path (Path): Explicit output path unique to the study/capacity/trial coordinate.

    Returns:
        None: This execution owns the report coordinate.

    Raises:
        FileExistsError: A prior or concurrent execution already owns this coordinate.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    claim = path.with_suffix(path.suffix + ".claim")
    try:
        with claim.open("x") as stream:
            stream.write("reserved\n")
    except FileExistsError:
        LOGGER.error("Study coordinate already claimed; select a fresh study or trial report path")
        raise FileExistsError("A prior study owns this report coordinate") from None
