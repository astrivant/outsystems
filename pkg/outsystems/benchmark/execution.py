"""
Schedule open-loop arrivals or closed-loop saturation with bounded active work and drain.
"""

from __future__ import annotations

import asyncio
import math
import random
import time
from collections.abc import Awaitable, Callable
from threading import Event
from typing import TYPE_CHECKING
from uuid import UUID, uuid5

from attrs import frozen
from outsystems_client import AsyncClient, Client, WorkRequest
from outsystems_client.exceptions import ClientError

if TYPE_CHECKING:
    from outsystems.benchmark.models import Stage


@frozen
class Outcome:
    """
    Preserve one work outcome without its private response or inventory payload.

    Attributes:
        state (str): Read, complete, rejected, failed or shed outcome.
        seconds (float): Duration from scheduled arrival for open-loop work, otherwise actual admission.
    """

    state: str
    seconds: float


def quantile(values: list[float], fraction: float) -> float | None:
    """
    Compute nearest-rank latency without inventing a value for an empty population.

    Args:
        values (list[float]): Observed client durations.
        fraction (float): Required quantile in (0, 1].

    Returns:
        float | None: Exact observed order statistic or missing evidence.

    Raises:
        ValueError: Quantile or measurements are outside the finite domain.
    """
    if not math.isfinite(fraction) or not 0 < fraction <= 1 or any(not math.isfinite(x) or x < 0 for x in values):
        raise ValueError("Quantiles require finite nonnegative durations")
    return sorted(values)[max(0, math.ceil(len(values) * fraction) - 1)] if values else None


def perform(client: Client, item: str, identity: UUID, read: bool, fresh: bool = True, orders: bool = False) -> str:
    """
    Execute one authoritative read or positive correction through the public SDK.

    Args:
        client (Client): Caller-owned synchronous pool.
        item (str): Observed catalog item identity.
        identity (UUID): Stable idempotency key for this work.
        read (bool): True selects a catalog read.
        fresh (bool): Select the authoritative SQL path or cache-backed comparison.
        orders (bool): Select inventory-consuming orders instead of positive corrections.

    Returns:
        str: Read, complete, rejected or failed outcome.
    """
    try:
        if read:
            client.catalog(fresh=fresh)
            return "read"
        return client.wait(client.submit(WorkRequest(item, identity, None if orders else 1)), timeout=30).state
    except ClientError:
        return "failed"


async def perform_async(client: AsyncClient, item: str, identity: UUID, read: bool, fresh: bool = True, orders: bool = False) -> str:
    """
    Execute the identical unit through the public asynchronous SDK.

    Args:
        client (AsyncClient): Caller-owned asynchronous pool.
        item (str): Observed catalog identity.
        identity (UUID): Stable idempotency key.
        read (bool): True selects a catalog read.
        fresh (bool): Select the authoritative SQL path or cache-backed comparison.
        orders (bool): Select inventory-consuming orders instead of positive corrections.

    Returns:
        str: Read, complete, rejected or failed outcome.
    """
    try:
        if read:
            await client.catalog(fresh=fresh)
            return "read"
        return (await client.wait(await client.submit(WorkRequest(item, identity, None if orders else 1)), timeout=30)).state
    except ClientError:
        return "failed"


async def execute(
    stage: Stage,
    invoke: Callable[[int, bool], Awaitable[str]],
    stop: Event,
    seed: int,
    observe: Callable[[Outcome], None] | None = None,
) -> tuple[tuple[Outcome, ...], float]:
    """
    Preserve every scheduled unit and count overload at the generator explicitly.

    Args:
        stage (Stage): Validated transformed phase.
        invoke (Callable[[int, bool], Awaitable[str]]): Owned transport operation accepting work index and read selection.
        stop (Event): Main-thread shutdown signal.
        seed (int): Local replay seed independent of shared random state.
        observe (Callable[[Outcome], None] | None): Optional process-owned sink for each terminal coordinate.

    Returns:
        tuple[tuple[Outcome, ...], float]: Input-ordered outcomes and complete wall time including drain.

    Raises:
        InterruptedError: Shutdown stops admission after draining active operations.
        RuntimeError: A coordinate or adapter outcome violates the execution contract.
    """
    rng = random.Random(seed)
    results: list[Outcome | None] = [None] * stage.requests
    pending: set[asyncio.Task[None]] = set()
    started = time.monotonic()

    async def one(index: int, read: bool, arrival: float) -> None:
        """
        Complete one admitted unit within the transport's bounded operation budget.

        Args:
            index (int): Stable work coordinate.
            read (bool): Selected work type.
            arrival (float): Intended arrival or closed-loop admission time.

        Returns:
            None: One terminal measurement occupies its original coordinate.

        Raises:
            RuntimeError: The adapter returns an unsupported outcome.
        """
        state = await invoke(index, read)
        if state not in {"read", "complete", "rejected", "failed"}:
            raise RuntimeError("A work adapter returned an unsupported outcome")
        result = Outcome(state, time.monotonic() - arrival)
        results[index] = result
        if observe is not None:
            observe(result)

    try:
        for index in range(stage.requests):
            if stop.is_set():
                break
            read = rng.random() < stage.read_fraction
            if stage.rate:
                arrival = started + index / stage.rate
                while not stop.is_set() and (remaining := arrival - time.monotonic()) > 0:
                    await asyncio.sleep(min(0.05, remaining))
            else:
                arrival = time.monotonic()
            finished = {task for task in pending if task.done()}
            for task in finished:
                task.result()
            pending -= finished
            if len(pending) >= stage.concurrency:
                if stage.rate:
                    result = Outcome("shed", 0)
                    results[index] = result
                    if observe is not None:
                        observe(result)
                    continue
                done, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    task.result()
                arrival = time.monotonic()
            if stop.is_set():
                break
            pending.add(asyncio.create_task(one(index, read, arrival)))
        if pending:
            await asyncio.gather(*pending)
    finally:
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
    if stop.is_set():
        raise InterruptedError("Load admission stopped after active work drained")
    rows = tuple(row for row in results if row is not None)
    if len(rows) != stage.requests:
        raise RuntimeError("A scheduled work coordinate lacks its terminal outcome")
    return rows, time.monotonic() - started


def work_identity(run_id: UUID, stage: str, index: int) -> UUID:
    """
    Keep retries stable while new executions receive distinct work envelopes.

    Args:
        run_id (UUID): Fresh execution namespace retained in the local report.
        stage (str): Unique phase identity.
        index (int): Input coordinate within the phase.

    Returns:
        UUID: Deterministic operation identity for this exact execution and coordinate.
    """
    return uuid5(run_id, f"{stage}:{index}")
