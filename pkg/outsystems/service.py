"""
Compose a stateless HTTP admission and read boundary with owned metrics.
"""

from __future__ import annotations

import logging
import time
from threading import Event
from typing import TYPE_CHECKING
from uuid import UUID

from attrs import define, field, frozen
from flask import Blueprint, Flask, Response, g, jsonify, request
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Counter, Gauge, Histogram, generate_latest
from werkzeug.exceptions import HTTPException, RequestEntityTooLarge

from outsystems.exceptions import ConflictingWork, DependencyUnavailable, InvalidWork
from outsystems.models import codec, parse_adjustment, parse_order
from outsystems.telemetry import EdgeMetrics

if TYPE_CHECKING:
    from outsystems.contracts import CatalogCache, Publisher, Store
    from outsystems.models import Inventory

LOGGER = logging.getLogger(__name__)


@define
class Status:
    """
    Own process-local admission state, dependency timings and bounded metrics.

    Attributes:
        stop (Event): Cooperative lifecycle signal.
        ready (bool): Local capability readiness snapshot.
        failed (bool): Failure requiring a nonzero process exit.
        registry (CollectorRegistry): Private measurement registry.
        requests (Counter): Completed HTTP response classes.
        work (Gauge): Current owned work count.
        outcomes (Counter): Collector outcome classes.
        dependencies (Histogram): Local dependency operation timings.
        traffic (EdgeMetrics): Measured inter-service boundaries.
    """

    stop: Event = field(factory=Event)
    ready: bool = False
    failed: bool = False
    registry: CollectorRegistry = field(factory=CollectorRegistry, repr=False)
    requests: Counter = field(init=False, repr=False)
    work: Gauge = field(init=False, repr=False)
    outcomes: Counter = field(init=False, repr=False)
    dependencies: Histogram = field(init=False, repr=False)
    traffic: EdgeMetrics = field(init=False, repr=False)

    def __attrs_post_init__(self) -> None:
        """
        Bind local measurements to this process's private registry.

        Returns:
            None: All owned metric instruments are available.
        """
        self.traffic = EdgeMetrics(self.registry, "api")
        self.requests = Counter("outsystems_requests_total", "Completed HTTP requests", ["outcome"], registry=self.registry)
        self.work = Gauge("outsystems_inflight", "Owned in-flight work", registry=self.registry)
        self.outcomes = Counter("outsystems_collector_total", "Durable or rejected collector outcomes", ["outcome"], registry=self.registry)
        self.dependencies = Histogram(
            "outsystems_dependency_seconds", "Owned dependency operation durations", ["dependency"], registry=self.registry
        )


@frozen
class ApiBuilder:
    """
    Inject runtime dependencies into a single Flask application.

    Attributes:
        store (Store): Authoritative SQL operations.
        publisher (Publisher): Acknowledged order admission.
        cache (CatalogCache): Generation-scoped catalog cache.
        status (Status): Process-local metrics and shutdown owner.
    """

    store: Store
    publisher: Publisher
    cache: CatalogCache
    status: Status

    def build(self, serving: bool = True) -> Flask:
        """
        Mount business routes, health, metrics and a central bounded error boundary.

        Args:
            serving (bool): False selects the collector's operational HTTP surface.

        Returns:
            Flask: One application with injected dependencies and request limits.
        """
        app = Flask(__name__)
        app.config["MAX_CONTENT_LENGTH"] = 8192
        api = Blueprint("orders", __name__)

        @app.before_request
        def start_timing() -> None:
            """
            Start payload-free business timing outside operational scrape requests.

            Returns:
                None: The request-local monotonic start and dependency map are initialized.
            """
            if request.path.startswith("/demo/"):
                g.request_started = time.perf_counter()
                g.dependency_timings = {}

        @api.before_request
        def admit() -> None:
            """
            Stop new business work before draining owned runtime resources.

            Returns:
                None: Admission remains open.

            Raises:
                DependencyUnavailable: Shutdown has started.
                RequestEntityTooLarge: The declared body exceeds the owned request limit.
            """
            if request.content_length is not None and request.content_length > 8192:
                raise RequestEntityTooLarge()
            if self.status.stop.is_set():
                raise DependencyUnavailable("Admission is closed")

        @api.get("/demo/read/items")
        def catalog() -> Response:
            """
            Read a cache-backed catalog without caching transaction receipts.

            Returns:
                Response: Validated inventory JSON.
            """
            with self.status.work.track_inprogress(), self.status.dependencies.labels("catalog").time():

                def fetch() -> list[Inventory]:
                    """
                    Observe the SQL fallback separately from cache traffic.

                    Returns:
                        list[Inventory]: Authoritative SQL catalog rows.
                    """
                    with self.status.traffic.scope("sql-write", "catalog"):
                        return self.store.catalog()

                rows = fetch() if request.args.get("fresh") == "true" else self.cache.catalog(fetch)
            response = jsonify(codec.unstructure(rows))
            response.headers["Cache-Control"] = "no-store"
            return response

        @api.post("/demo/write/orders")
        def submit() -> tuple[Response, int]:
            """
            Acknowledge Kafka admission separately from durable SQL completion.

            Returns:
                tuple[Response, int]: Committed result or broker-acknowledged acceptance.

            """
            order = parse_order(request.get_json(silent=True))
            with self.status.dependencies.labels("kafka").time(), self.status.traffic.scope("kafka", "publish"):
                self.publisher.publish(order)
            response = jsonify({**order.wire(), "state": "queued"})
            response.headers["Location"] = "/demo/read/orders/" + str(order.request_id)
            return response, 202

        @api.get("/demo/read/orders/<identity>")
        def receipt(identity: str) -> tuple[Response, int]:
            """
            Read an uncached receipt and verify the expected item when supplied.

            Args:
                identity (str): UUID from the public route.

            Returns:
                tuple[Response, int]: Pending, committed or rejected work.

            Raises:
                InvalidWork: The identity is malformed.
                ConflictingWork: The identity belongs to another item.
            """
            try:
                request_id = UUID(identity)
            except ValueError as error:
                raise InvalidWork("The request identity is invalid") from error
            with (
                self.status.work.track_inprogress(),
                self.status.dependencies.labels("sql").time(),
                self.status.traffic.scope("sql-write", "receipt"),
            ):
                result = self.store.receipt(request_id)
            if result is None:
                return jsonify({"requestId": str(request_id), "state": "queued"}), 202
            expected = request.args.get("itemId")
            if expected is not None and expected != result.item_id:
                raise ConflictingWork("The identity belongs to another item")
            return jsonify(result.wire()), 200 if result.accepted else 409

        @api.post("/demo/write/inventory-adjustments")
        def adjust_stock() -> tuple[Response, int]:
            """
            Queue an idempotent correction while keeping the API SQL principal read-only.

            Returns:
                tuple[Response, int]: Broker-acknowledged admission with a receipt location.
            """
            work = parse_adjustment(request.get_json(silent=True))
            with self.status.dependencies.labels("kafka").time(), self.status.traffic.scope("kafka", "publish"):
                self.publisher.publish(work)
            response = jsonify({**work.wire(), "state": "queued"})
            response.headers["Location"] = "/demo/read/inventory-adjustments/" + str(work.request_id)
            return response, 202

        @api.get("/demo/read/inventory-adjustments/<identity>")
        def adjustment_receipt(identity: str) -> tuple[Response, int]:
            """
            Read a stock correction's durable outcome from the primary.

            Args:
                identity (str): Stable adjustment UUID.

            Returns:
                tuple[Response, int]: Pending, committed or rejected adjustment.

            Raises:
                InvalidWork: The identity is malformed.
            """
            try:
                request_id = UUID(identity)
            except ValueError as error:
                raise InvalidWork("The request identity is invalid") from error
            with (
                self.status.work.track_inprogress(),
                self.status.dependencies.labels("sql").time(),
                self.status.traffic.scope("sql-write", "receipt"),
            ):
                result = self.store.adjustment_receipt(request_id)
            if result is None:
                return jsonify({"requestId": str(request_id), "state": "queued"}), 202
            return jsonify(result.wire()), 200 if result.accepted else 409

        if serving:
            app.register_blueprint(api)

        @app.get("/healthz")
        def live() -> Response:
            """
            Expose process liveness independently of dependencies.

            Returns:
                Response: A bounded live status.
            """
            return jsonify({"status": "live"})

        @app.get("/readyz")
        def ready() -> tuple[Response, int]:
            """
            Check API dependencies or the collector's local readiness snapshot.

            Returns:
                tuple[Response, int]: Readiness state and its HTTP status.
            """
            if self.status.stop.is_set():
                return jsonify({"status": "draining"}), 503
            if serving:
                self.publisher.ping()
                self.status.ready = True
            elif not self.status.ready:
                return jsonify({"status": "starting"}), 503
            return jsonify({"status": "ready"}), 200

        @app.get("/readyz/read")
        def read_ready() -> tuple[Response, int]:
            """
            Expose SQL-read readiness independently of queued write admission.

            Returns:
                tuple[Response, int]: Read capability readiness.
            """
            if self.status.stop.is_set() or not serving:
                return jsonify({"status": "unavailable"}), 503
            self.store.ping()
            return jsonify({"status": "ready"}), 200

        @app.get("/metrics")
        def metrics() -> Response:
            """
            Export the owned process registry without external reads.

            Returns:
                Response: Prometheus metrics with bounded labels.
            """
            return Response(generate_latest(self.status.registry), content_type=CONTENT_TYPE_LATEST)

        @app.get("/status")
        def status() -> Response:
            """
            Expose the local admission and readiness snapshot.

            Returns:
                Response: Bounded runtime status without request identities.
            """
            return jsonify(
                {
                    "admitting": not self.status.stop.is_set(),
                    "ready": self.status.ready,
                    "message": "draining" if self.status.stop.is_set() else "running",
                }
            )

        @app.errorhandler(Exception)
        def failure(error: Exception) -> tuple[Response, int]:
            """
            Preserve HTTP diagnostics while excluding native SDK payloads from logs.

            Args:
                error (Exception): Application or dependency failure at the HTTP boundary.

            Returns:
                tuple[Response, int]: Bounded failure response and meaningful status.
            """
            if isinstance(error, HTTPException):
                code = error.code or 500
            elif isinstance(error, InvalidWork):
                code = 400
            elif isinstance(error, ConflictingWork):
                code = 409
            elif isinstance(error, DependencyUnavailable):
                code = 503
            else:
                code = 500
            LOGGER.info("HTTP work failed: type=%s status=%s", type(error).__name__, code)
            return jsonify({"error": "work-unavailable" if code >= 500 else "invalid-work"}), code

        @app.after_request
        def completed(response: Response) -> Response:
            """
            Record only bounded status classes after response construction.

            Args:
                response (Response): Owned response.

            Returns:
                Response: The unchanged response.
            """
            if "request_started" in g:
                timings: dict[str, float] = g.get("dependency_timings", {})
                total = time.perf_counter() - g.request_started
                self.status.traffic.server_time.labels("api", "server", self.status.traffic.stack).observe(total)
                response.headers["Server-Timing"] = ",".join(
                    [f"api;dur={total * 1000:.3f}", *[f"{target};dur={seconds * 1000:.3f}" for target, seconds in sorted(timings.items())]]
                )
                response.headers["X-Outsystems-Controller"] = "static"
            self.status.requests.labels(str(response.status_code // 100) + "xx").inc()
            return response

        return app
