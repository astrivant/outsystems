"""
Generate replayable mixed traffic and run bounded thread or async load against the public client.
"""

from __future__ import annotations

import asyncio
import logging
import math
import random
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID, uuid4, uuid5

from attrs import frozen

from outsystems_client.async_client import AsyncClient
from outsystems_client.client import Client
from outsystems_client.exceptions import ClientError
from outsystems_client.models import WorkRequest, item_id

LOGGER = logging.getLogger(__name__)
MAX_CASES = 100000


@frozen
class Case:
    """
    Select a catalog read or one immutable write.

    Attributes:
        work (WorkRequest | None): An order/correction, otherwise a catalog read.
    """

    work: WorkRequest | None = None


@frozen
class Measurement:
    """
    Preserve a request's ordered outcome without logging its payload.

    Attributes:
        case (Case): Exact replay input.
        seconds (float): Client-observed duration, including retries and selected completion polling.
        state (str): Read, queued, complete, rejected or failed.
        status_code (int | None): Error HTTP status, otherwise absent.
    """

    case: Case
    seconds: float
    state: str
    status_code: int | None = None


@frozen
class Report:
    """
    Keep elapsed wall time separate from cumulative request durations.

    Attributes:
        measurements (tuple[Measurement, ...]): Input-ordered outcomes.
        seconds (float): Entire load execution wall time.
    """

    measurements: tuple[Measurement, ...]
    seconds: float

    def summary(self) -> dict[str, int | float]:
        """
        Summarize admission, durable decisions, failures and end-user throughput separately.

        Returns:
            dict[str, int | float]: Bounded counts, wall time and rates; queued writes remain separate from completions.
        """
        counts = {
            state: sum(row.state == state for row in self.measurements) for state in ("read", "queued", "complete", "rejected", "failed")
        }
        elapsed = self.seconds
        return {
            **counts,
            "attempted": len(self.measurements),
            "seconds": elapsed,
            "attempted_per_second": len(self.measurements) / elapsed if elapsed > 0 else 0,
            "successful_per_second": (counts["read"] + counts["complete"]) / elapsed if elapsed > 0 else 0,
        }


def generate(
    items: Sequence[str], count: int, *, seed: int = 0, read_fraction: float = 0.8, run_id: UUID | None = None
) -> tuple[Case, ...]:
    """
    Reproduce a traffic shape while assigning fresh write identities to each new run.

    Args:
        items (Sequence[str]): Explicit known catalog identities.
        count (int): Total cases, bounded to one hundred thousand.
        seed (int): Local generator seed controlling the read/write mix and selected items.
        read_fraction (float): Proportion of independent draws selecting catalog reads.
        run_id (UUID | None): Explicit replay namespace; None creates fresh operation identities.

    Returns:
        tuple[Case, ...]: Stable input ordering, with UUID5 identities for writes within the selected run.

    Raises:
        ValueError: Items, count, fraction or replay identity are invalid.
    """
    selected = tuple(item_id(value) for value in items)
    if (
        not selected
        or type(count) is not int
        or not 0 <= count <= MAX_CASES
        or not math.isfinite(read_fraction)
        or not 0 <= read_fraction <= 1
        or (run_id is not None and not isinstance(run_id, UUID))
    ):
        raise ValueError("Traffic requires items, a bounded count, a fraction and an optional UUID")
    rng = random.Random(seed)
    identity = run_id if run_id is not None else uuid4()
    return tuple(
        Case() if rng.random() < read_fraction else Case(WorkRequest(rng.choice(selected), uuid5(identity, str(index))))
        for index in range(count)
    )


def validate(cases: Sequence[Case], concurrency: int, completion_timeout: float) -> None:
    """
    Validate load admission bounds before creating workers.

    Args:
        cases (Sequence[Case]): Fixed input set.
        concurrency (int): Active worker ceiling.
        completion_timeout (float): Each queued write's polling budget.

    Returns:
        None: All bounds are finite and supported.

    Raises:
        ValueError: The requested run exceeds a supported bound.
    """
    if (
        len(cases) > MAX_CASES
        or type(concurrency) is not int
        or not 1 <= concurrency <= 1024
        or not math.isfinite(completion_timeout)
        or completion_timeout <= 0
    ):
        raise ValueError("Load execution requires finite bounded workers, cases and polling")


def run(client: Client, cases: Sequence[Case], *, concurrency: int = 4, completion: bool = True, completion_timeout: float = 30) -> Report:
    """
    Reuse a caller-owned pool across a bounded thread executor.

    Args:
        client (Client): Shared thread-safe client; the caller retains closure ownership.
        cases (Sequence[Case]): Explicit traffic inputs, retained in report order.
        concurrency (int): Worker ceiling, including queued receipt polling.
        completion (bool): Wait for durable write outcomes; False measures admission separately.
        completion_timeout (float): Per-write polling budget in seconds.

    Returns:
        Report: Every attempted case, business rejection, dependency failure and total wall time.
    """
    validate(cases, concurrency, completion_timeout)
    cases = tuple(cases)
    LOGGER.info("Thread traffic started: cases=%s workers=%s completion=%s", len(cases), concurrency, completion)

    def measure(case: Case) -> Measurement:
        """
        Measure one unit while preserving its stable retry input.

        Args:
            case (Case): Catalog read or immutable write.

        Returns:
            Measurement: Duration and bounded outcome, including expected API failures.
        """
        started = time.monotonic()
        state: str = "read"
        status: int | None = None
        try:
            if case.work is None:
                client.catalog()
            else:
                result = client.submit(case.work)
                if completion:
                    result = client.wait(result, timeout=completion_timeout)
                state = result.state
        except ClientError as error:
            state, status = "failed", error.status_code
        return Measurement(case, time.monotonic() - started, state, status)

    started = time.monotonic()
    executor = ThreadPoolExecutor(max_workers=concurrency, thread_name_prefix="outsystems-load")
    try:
        rows = tuple(executor.map(measure, cases, buffersize=concurrency))
    finally:
        # Cancel queued inputs on interruption and join the bounded active requests before returning.
        executor.shutdown(wait=True, cancel_futures=True)
    result = Report(rows, time.monotonic() - started)
    LOGGER.info("Thread traffic completed: cases=%s failed=%s", len(rows), result.summary()["failed"])
    return result


async def run_async(
    client: AsyncClient, cases: Sequence[Case], *, concurrency: int = 4, completion: bool = True, completion_timeout: float = 30
) -> Report:
    """
    Share a caller-owned pool across a fixed set of cooperatively cancelled async workers.

    Args:
        client (AsyncClient): Event-loop-owned client; the caller retains closure ownership.
        cases (Sequence[Case]): Explicit traffic inputs, retained in report order.
        concurrency (int): Active task ceiling, including queued receipt polling.
        completion (bool): Wait for durable write outcomes; False measures broker admission.
        completion_timeout (float): Per-write polling budget in seconds.

    Returns:
        Report: Input-ordered outcomes and entire run wall time.

    Raises:
        RuntimeError: A successful worker group leaves an unmeasured input.
    """
    validate(cases, concurrency, completion_timeout)
    cases = tuple(cases)
    LOGGER.info("Async traffic started: cases=%s workers=%s completion=%s", len(cases), concurrency, completion)
    source = iter(enumerate(cases))
    results: list[Measurement | None] = [None] * len(cases)

    async def worker() -> None:
        """
        Claim the next input synchronously before awaiting any request.

        Returns:
            None: The shared input iterator is exhausted or cancellation propagates.
        """
        for index, case in source:
            started = time.monotonic()
            state: str = "read"
            status: int | None = None
            try:
                if case.work is None:
                    await client.catalog()
                else:
                    outcome = await client.submit(case.work)
                    if completion:
                        outcome = await client.wait(outcome, timeout=completion_timeout)
                    state = outcome.state
            except ClientError as error:
                state, status = "failed", error.status_code
            results[index] = Measurement(case, time.monotonic() - started, state, status)

    started = time.monotonic()
    async with asyncio.TaskGroup() as group:
        for _ in range(min(concurrency, len(cases))):
            group.create_task(worker())
    # TaskGroup success guarantees every claimed input returned a measurement.
    rows: list[Measurement] = []
    for row in results:
        if row is None:
            raise RuntimeError("An async traffic case lacks a measurement")
        rows.append(row)
    result = Report(tuple(rows), time.monotonic() - started)
    LOGGER.info("Async traffic completed: cases=%s failed=%s", len(rows), result.summary()["failed"])
    return result
