"""
Export bounded study summaries and measured service edges through one owned registry.
"""

from __future__ import annotations

import math
import re
from http import HTTPStatus
from threading import Lock
from typing import TYPE_CHECKING

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram

if TYPE_CHECKING:
    from outsystems_client.observations import HttpSample

    from outsystems.benchmark.execution import Outcome
    from outsystems.benchmark.models import Profile

TIMING = re.compile(r"(iis-read|iis-write|api|sql-read|sql-write|sql|kafka|dragonfly);dur=([0-9]+(?:\.[0-9]+)?)")
BUCKETS = (0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60)


class Measurements:
    """
    Own process-local instruments with explicit study identities and bounded role labels.
    """

    def __init__(
        self,
        profile: Profile,
        capacity: int,
        controller: str,
        trial: int,
        study_id: str,
        target: str,
        client: str = "async",
        capacity_unit: str = "replicas",
        seed: int = 20261213,
        stack: str = "outsystems",
    ) -> None:
        """
        Bind matching inputs before admitting any measured work.

        Args:
            profile (Profile): Validated workload and acceptance contract.
            capacity (int): Explicit experimental capacity coordinate.
            controller (str): Static or PID comparison label.
            trial (int): Bounded repeated trial coordinate.
            study_id (str): Caller-selected comparison family, shared across its capacity points.
            target (str): Gateway, IIS or API endpoint alias, independent of its private address.
            client (str): Async or threaded transport comparison.
            capacity_unit (str): Replica, CPU, memory or node capacity geometry.
            seed (int): Matched workload-shape seed.
            stack (str): Logical deployment scope shared with runtime instrumentation.

        Raises:
            ValueError: A logical role or study coordinate is invalid.
        """
        if (
            not re.fullmatch(r"[a-z][a-z0-9-]{0,47}", stack)
            or client not in {"async", "threads"}
            or capacity_unit not in {"replicas", "cpu-cores", "memory-gib", "nodes"}
            or controller not in {"pid", "static"}
            or not 1 <= trial <= 10
            or not re.fullmatch(r"[a-z][a-z0-9-]{0,47}", study_id)
            or target not in {"gateway", "iis", "api"}
        ):
            raise ValueError("Invalid finite study labels")
        self.registry = CollectorRegistry()
        self.export_ready = Gauge(
            "outsystems_benchmark_export_ready", "Exporter has initialized its owned registry", registry=self.registry
        )
        self.export_ready.set(1)
        self.target = target
        self.stack = stack
        self.labels = {
            "study_id": study_id,
            "profile": profile.name,
            "kind": profile.kind,
            "capacity": str(capacity),
            "controller": controller,
            "trial": str(trial),
            "profile_sha": profile.digest(),
            "client": client,
            "capacity_unit": capacity_unit,
            "target_service": target,
            "seed": str(seed),
            "stack": stack,
        }
        names = list(self.labels) + ["stage"]
        self.capacity = Gauge("outsystems_benchmark_capacity", "Declared verified capacity units", names, registry=self.registry)
        self.work = Counter("outsystems_benchmark_work_total", "Observed work outcomes", names + ["outcome"], registry=self.registry)
        self.http = Counter(
            "outsystems_benchmark_http_total", "Every HTTP attempt by status class", names + ["status"], registry=self.registry
        )
        for stage in profile.stages:
            for outcome in ("read", "complete", "rejected", "failed", "shed"):
                self.work.labels(**self.labels, stage=stage.name, outcome=outcome).inc(0)
        self.stage = "warmup"
        self.seconds = Gauge("outsystems_benchmark_seconds", "Measured phase wall time", names, registry=self.registry)
        self.units = Gauge(
            "outsystems_benchmark_units", "Work outcomes including generator shedding", names + ["outcome"], registry=self.registry
        )
        self.p95 = Gauge("outsystems_benchmark_p95_seconds", "Nearest-rank client work latency", names, registry=self.registry)
        self.valid = Gauge(
            "outsystems_benchmark_valid",
            "Sampled capacity, controller and reported budgets match the declaration",
            names,
            registry=self.registry,
        )
        self.passed = Gauge("outsystems_benchmark_slo_pass", "Profile acceptance criteria pass", names, registry=self.registry)
        self.edges = Histogram(
            "outsystems_edge_seconds",
            "Observed client or reported server boundary duration",
            ["source", "target", "operation", "outcome", "observer", "stack"],
            buckets=BUCKETS,
            registry=self.registry,
        )
        self.server_time = Histogram(
            "outsystems_server_seconds",
            "Observed admitted server time",
            ["service", "observer", "stack"],
            buckets=BUCKETS,
            registry=self.registry,
        )
        self.headers = Gauge(
            "outsystems_benchmark_timing_headers",
            "Attempts with supported server timing evidence",
            names + ["coverage"],
            registry=self.registry,
        )
        self.controllers: set[str] = set()
        self.lock = Lock()
        self.budget = Gauge(
            "outsystems_benchmark_sql_budget_evidence",
            "SQL budget evidence by validity class",
            names + ["coverage"],
            registry=self.registry,
        )
        self.budget_violations = 0

    def observe(self, sample: HttpSample) -> None:
        """
        Record all HTTP attempts while retaining missing server evidence as missing.

        Args:
            sample (HttpSample): Payload-free client observation after bounded body processing.

        Returns:
            None: Monotonic histograms contain only observed boundaries.
        """
        with self.lock:
            self.controllers.add(sample.controller if sample.controller in {"pid", "static"} else "unknown")
            budget = sample.sql_budget.split(":")
            if len(budget) == 3 and all(re.fullmatch(r"[0-9]{1,8}", n) for n in budget):
                workers, pool, ceiling = map(int, budget)
                valid = workers > 0 and pool > 0 and workers * pool <= ceiling
                self.budget.labels(**self.labels, stage=self.stage, coverage="valid" if valid else "violation").inc()
                self.budget_violations += int(not valid)
            else:
                self.budget.labels(**self.labels, stage=self.stage, coverage="unknown").inc()
        outcome = "error" if sample.status is None or sample.status >= 400 else "success"
        status = (
            "transport"
            if sample.status is None
            else str(sample.status)
            if sample.status in {HTTPStatus.CONFLICT, HTTPStatus.TOO_MANY_REQUESTS}
            else f"{sample.status // 100}xx"
        )
        self.http.labels(**self.labels, stage=self.stage, status=status).inc()
        timings = {
            name: float(value) / 1000
            for name, value in TIMING.findall(sample.server_timing)
            if math.isfinite(float(value)) and 0 <= float(value) <= 120000
        }
        owner = next((name for name in ("iis-read", "iis-write", "api") if name in timings), None)
        destination = self.target
        if destination == "iis":
            destination = owner or ("iis-write" if sample.write else "iis-read")
        self.edges.labels("load", destination, sample.operation, outcome, "client-http", self.stack).observe(sample.seconds)
        # Prometheus instruments serialize their own updates; coverage uses additive gauges too.
        self.headers.labels(**self.labels, stage=self.stage, coverage="attempts").inc()
        if owner is not None:
            self.headers.labels(**self.labels, stage=self.stage, coverage="supported").inc()
            self.server_time.labels(owner, "server-header", self.stack).observe(timings[owner])
            if self.target == "gateway":
                self.edges.labels(self.target, owner, "server", outcome, "server-header", self.stack).observe(timings[owner])
            for name, seconds in timings.items():
                if name != owner:
                    self.edges.labels(owner, name, "dependency", outcome, "server-header", self.stack).observe(seconds)

    def record(self, outcome: Outcome) -> None:
        """
        Export each scheduled work outcome while its stage is still running.

        Args:
            outcome (Outcome): Actual completion, failure or generator shedding.

        Returns:
            None: Live throughput and loss counters advance once per work coordinate.
        """
        self.work.labels(**self.labels, stage=self.stage, outcome=outcome.state).inc()
