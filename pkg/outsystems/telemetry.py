"""
Measure actual dependency boundaries using bounded service aliases and payload-free logs.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager

from attrs import define, field
from flask import has_request_context, request
from prometheus_client import CollectorRegistry, Histogram

LOGGER = logging.getLogger(__name__)
SERVICES = {"api", "collector", "sql-write", "kafka", "dragonfly"}
TIMING_KEY = "outsystems.timing"


@define
class RequestTiming:
    """
    Keep timing ownership inside one WSGI request instead of its shared application context.

    Attributes:
        started (float): Monotonic instant when this request entered the application.
        dependencies (dict[str, float]): Bounded logical-peer durations for this request.
    """

    started: float
    dependencies: dict[str, float] = field(factory=dict)


class EdgeMetrics:
    """
    Bind one process's dependency observations to its local Prometheus registry.
    """

    def __init__(self, registry: CollectorRegistry, service: str) -> None:
        """
        Allocate bounded edge labels without resolving endpoints.

        Args:
            registry (CollectorRegistry): Caller-owned metric registry.
            service (str): Logical process alias.

        Raises:
            ValueError: A logical role or study coordinate is invalid.
        """
        if service not in SERVICES:
            raise ValueError("Unknown telemetry service alias")
        self.service = service
        self.stack = "outsystems"
        self.server_time = Histogram(
            "outsystems_server_seconds",
            "Observed admitted server time",
            ["service", "observer", "stack"],
            buckets=(0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60),
            registry=registry,
        )
        self.histogram = Histogram(
            "outsystems_edge_seconds",
            "Observed service-boundary elapsed time",
            ["source", "target", "operation", "outcome", "observer", "stack"],
            buckets=(0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60),
            registry=registry,
        )

    def record(self, target: str, operation: str, seconds: float, failed: bool, source: str | None = None) -> None:
        """
        Record one observed boundary and a structured log suitable for existing Loki ingestion.

        Args:
            target (str): Explicit logical peer alias.
            operation (str): Code-owned finite operation name.
            seconds (float): Monotonic client/consumer observation.
            failed (bool): Boundary failure flag.
            source (str | None): Explicit producer-side alias for consumed-record delivery.

        Returns:
            None: The observed edge is exported without endpoints, work IDs or payloads.

        Raises:
            ValueError: A caller supplies an unsupported service alias.
        """
        origin = self.service if source is None else source
        if target not in SERVICES or origin not in SERVICES:
            raise ValueError("Unknown telemetry peer alias")
        outcome = "error" if failed else "success"
        self.histogram.labels(origin, target, operation, outcome, "server", self.stack).observe(seconds)
        LOGGER.debug(
            json.dumps(
                {
                    "event": "service_edge",
                    "source": origin,
                    "target": target,
                    "operation": operation,
                    "seconds": round(seconds, 6),
                    "outcome": outcome,
                },
                sort_keys=True,
            )
        )
        if has_request_context():
            timing = request.environ.get(TIMING_KEY)
            if isinstance(timing, RequestTiming):
                timing.dependencies[target] = timing.dependencies.get(target, 0) + seconds

    @contextmanager
    def scope(self, target: str, operation: str) -> Iterator[None]:
        """
        Preserve timing of both successful and failing dependency calls.

        Args:
            target (str): Code-owned peer alias.
            operation (str): Code-owned operation label.

        Yields:
            None: The caller executes its owned dependency operation.
        """
        started = time.perf_counter()
        succeeded = False
        try:
            yield
            succeeded = True
        finally:
            self.record(target, operation, time.perf_counter() - started, not succeeded)
