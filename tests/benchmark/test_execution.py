"""
Check complete work accounting and owned cancellation through deterministic async barriers.
"""

from __future__ import annotations

import asyncio
from threading import Event

import pytest
from attrs import asdict
from hypothesis import given
from hypothesis import strategies as st
from outsystems.benchmark.execution import Outcome, execute, quantile
from outsystems.benchmark.models import Stage, scaled


@given(st.integers(1, 16), st.integers(1, 1000))
def test_strong_and_weak_transformations_preserve_inputs(capacity: int, work: int) -> None:
    """
    Keep strong work fixed and weak work proportional to explicit capacity.

    Args:
        capacity (int): Generated finite capacity coordinate.
        work (int): Generated base work count.

    Returns:
        None: The input stays immutable and both transformation laws hold.
    """
    stage = Stage("measure", work, 4, 10, 0.5)
    before = asdict(stage)
    assert scaled(stage, "strong", capacity).requests == work
    weak = scaled(stage, "weak", capacity)
    assert weak.requests == capacity * work
    assert weak.rate == capacity * stage.rate
    assert weak.concurrency == capacity * stage.concurrency
    assert asdict(stage) == before


def test_open_loop_sheds_without_creating_an_unbounded_task_queue() -> None:
    """
    Hold the one active worker until every later scheduled unit is explicitly shed.

    Returns:
        None: Exact unit coverage and the active ceiling hold independently of sleep timing.
    """

    async def scenario() -> None:
        """
        Coordinate arrival and release through observed outcomes.

        Returns:
            None: One active unit and three shed units complete.
        """
        gate = asyncio.Event()
        observations: list[Outcome] = []
        calls: list[int] = []

        async def invoke(index: int, read: bool) -> str:
            """
            Hold owned work until the observer releases the barrier.

            Args:
                index (int): Original input coordinate.
                read (bool): Seed-selected work type.

            Returns:
                str: One completed catalog read.
            """
            del read
            calls.append(index)
            await gate.wait()
            return "read"

        def observe(outcome: Outcome) -> None:
            """
            Release active work after all later arrivals have been accounted for.

            Args:
                outcome (Outcome): Observed terminal coordinate.

            Returns:
                None: The bounded barrier eventually opens.
            """
            observations.append(outcome)
            if sum(x.state == "shed" for x in observations) == 3:
                gate.set()

        rows, seconds = await execute(Stage("pressure", 4, 1, 10000, 1.0), invoke, Event(), 1, observe)
        assert calls == [0]
        assert [r.state for r in rows] == ["read", "shed", "shed", "shed"]
        assert len(observations) == 4 and seconds >= 0

    asyncio.run(scenario())


def test_shutdown_drains_the_owned_call_and_preserves_nonzero_completion() -> None:
    """
    Request shutdown from the first operation and reject a partial study.

    Returns:
        None: The first operation drains and the caller receives InterruptedError.
    """
    stop = Event()
    calls: list[int] = []

    async def invoke(index: int, read: bool) -> str:
        """
        Complete one unit while closing further admission.

        Args:
            index (int): Original input coordinate.
            read (bool): Seed-selected type.

        Returns:
            str: One observed catalog read.
        """
        del read
        calls.append(index)
        stop.set()
        return "read"

    with pytest.raises(InterruptedError):
        asyncio.run(execute(Stage("drain", 10, 1, 0, 1.0), invoke, stop, 1))
    assert calls == [0]


def test_quantiles_preserve_missing_and_reject_nonfinite_measurements() -> None:
    """
    Use actual order statistics and retain empty evidence explicitly.

    Returns:
        None: Values follow nearest rank and invalid domains fail.
    """
    assert quantile([], 0.95) is None
    assert quantile([1, 2, 3, 4], 0.75) == 3
    with pytest.raises(ValueError):
        quantile([float("nan")], 0.95)


def test_scaled_profile_preserves_order_and_cache_semantics() -> None:
    """
    Preserve business semantics while varying only weak-scaling capacity.

    Returns:
        None: Transformed work keeps its explicit order and cache choices.
    """
    stage = Stage("orders", 4, 2, 0, 0.0, False, "orders")
    assert scaled(stage, "weak", 2) == Stage("orders", 8, 4, 0, 0.0, False, "orders")
