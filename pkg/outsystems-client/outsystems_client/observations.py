"""
Expose payload-free HTTP attempt observations to an optional caller-owned sink.
"""

from __future__ import annotations

from attrs import frozen


@frozen
class HttpSample:
    """
    Describe one attempt, including retries, without endpoint or work identities.

    Attributes:
        operation (str): Catalog, submit or receipt operation.
        write (bool): True when the attempt targets the write endpoint.
        seconds (float): Monotonic duration through bounded body consumption or failure.
        status (int | None): HTTP status, or None for transport failure.
        server_timing (str): Bounded Server-Timing header; consumers select supported metric names.
        controller (str): Optional bounded server-reported PID/static mode.
        sql_budget (str): Optional workers:per-worker-pool:pod-budget observation.
    """

    operation: str
    write: bool
    seconds: float
    status: int | None
    server_timing: str
    controller: str = ""
    sql_budget: str = ""
