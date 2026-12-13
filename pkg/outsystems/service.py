"""
Compose a stateless HTTP admission and read boundary with owned metrics.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from http import HTTPStatus
from importlib.resources import files
from threading import BoundedSemaphore, Event
from typing import TYPE_CHECKING
from uuid import UUID

from attrs import define, field, frozen
from flask import Blueprint, Flask, Response, jsonify, request
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Counter, Gauge, Histogram, generate_latest
from werkzeug.exceptions import HTTPException, RequestEntityTooLarge, ServiceUnavailable

from outsystems.exceptions import ConflictingWork, DependencyUnavailable, InvalidWork
from outsystems.models import codec, parse_adjustment, parse_order
from outsystems.telemetry import TIMING_KEY, EdgeMetrics, RequestTiming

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
        queue_depth (Callable[[], int]): Local pending HTTP-task count supplied by the runtime.
        queued (Gauge): Pending HTTP tasks, excluding currently executing work.
        business_limit (int): Active business-work ceiling, reserving a separate operational thread.
        admission (BoundedSemaphore): Request-lifetime business permits.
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
    queue_depth: Callable[[], int] = field(default=lambda: 0, repr=False)
    queued: Gauge = field(init=False, repr=False)
    business_limit: int = 16
    admission: BoundedSemaphore = field(init=False, repr=False)

    def __attrs_post_init__(self) -> None:
        """
        Bind local measurements to this process's private registry.

        Returns:
            None: All owned metric instruments are available.

        Raises:
            ValueError: The business-work ceiling is outside the supported thread budget.
        """
        if type(self.business_limit) is not int or not 1 <= self.business_limit <= 16:
            raise ValueError("Business concurrency requires 1-16 worker slots")
        self.admission = BoundedSemaphore(self.business_limit)
        self.traffic = EdgeMetrics(self.registry, "api")
        self.requests = Counter("outsystems_requests_total", "Completed HTTP requests", ["outcome"], registry=self.registry)
        self.work = Gauge("outsystems_inflight", "Owned in-flight business work", registry=self.registry)
        self.queued = Gauge("outsystems_http_queued", "Owned pending HTTP tasks", registry=self.registry)
        self.queued.set_function(lambda: self.queue_depth())
        self.outcomes = Counter("outsystems_collector_total", "Durable or rejected collector outcomes", ["outcome"], registry=self.registry)
        self.dependencies = Histogram(
            "outsystems_dependency_seconds", "Owned dependency operation durations", ["dependency"], registry=self.registry
        )

    @property
    def http_threads(self) -> int:
        """
        Preserve one operational slot beyond the admitted business-work ceiling.

        Returns:
            int: Configured business workers plus one explicit operational worker.
        """
        return self.business_limit + 1

    def snapshot(self) -> dict[str, bool | int | str]:
        """
        Read local admission, readiness and owned work counts without dependency calls.

        Returns:
            dict[str, bool | int | str]: Bounded process status and current work measurements.
        """
        inflight = int(next(iter(self.work.collect())).samples[0].value)
        return {
            "admitting": not self.stop.is_set(),
            "ready": self.ready,
            "failed": self.failed,
            "message": "draining" if self.stop.is_set() else "running",
            "inflight": inflight,
            "queued": self.queue_depth(),
        }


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
        app = Flask(__name__, static_folder=None)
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
                request.environ[TIMING_KEY] = RequestTiming(time.perf_counter())

        @api.before_request
        def admit() -> None:
            """
            Stop new business work before draining owned runtime resources.

            Returns:
                None: Admission remains open.

            Raises:
                DependencyUnavailable: Shutdown has started.
                RequestEntityTooLarge: The declared body exceeds the owned request limit.
                ServiceUnavailable: The active business-work ceiling has been reached.
            """
            if request.content_length is not None and request.content_length > 8192:
                raise RequestEntityTooLarge()
            if self.status.stop.is_set():
                raise DependencyUnavailable("Admission is closed")
            if not self.status.admission.acquire(blocking=False):
                raise ServiceUnavailable()
            request.environ["outsystems.owns_business_work"] = True
            self.status.work.inc()

        @app.teardown_request
        def release_work(error: BaseException | None) -> None:
            """
            Release each admitted HTTP unit once after success or an exception.

            Args:
                error (BaseException | None): Active request failure, already handled by Flask.

            Returns:
                None: Request-owned work accounting is closed exactly once.
            """
            del error
            if request.environ.pop("outsystems.owns_business_work", False):
                self.status.work.dec()
                self.status.admission.release()

        @api.get("/demo/read/items")
        def catalog() -> Response:
            """
            Read a cache-backed catalog without caching transaction receipts.

            Returns:
                Response: Validated inventory JSON.
            """
            with self.status.dependencies.labels("catalog").time():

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
            return response, HTTPStatus.ACCEPTED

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
                self.status.dependencies.labels("sql").time(),
                self.status.traffic.scope("sql-write", "receipt"),
            ):
                result = self.store.receipt(request_id)
            if result is None:
                return jsonify({"requestId": str(request_id), "state": "queued"}), HTTPStatus.ACCEPTED
            expected = request.args.get("itemId")
            if expected is not None and expected != result.item_id:
                raise ConflictingWork("The identity belongs to another item")
            return jsonify(result.wire()), HTTPStatus.OK if result.accepted else HTTPStatus.CONFLICT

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
            return response, HTTPStatus.ACCEPTED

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
                self.status.dependencies.labels("sql").time(),
                self.status.traffic.scope("sql-write", "receipt"),
            ):
                result = self.store.adjustment_receipt(request_id)
            if result is None:
                return jsonify({"requestId": str(request_id), "state": "queued"}), HTTPStatus.ACCEPTED
            return jsonify(result.wire()), HTTPStatus.OK if result.accepted else HTTPStatus.CONFLICT

        if serving:
            app.register_blueprint(api)

        @app.get("/openapi.json")
        def contract_document() -> Response:
            """
            Serve the packaged contract for this process's actual capability surface.

            Returns:
                Response: Versioned OpenAPI JSON without deployment-specific endpoints.
            """
            name = "openapi-api.json" if serving else "openapi-collector.json"
            return Response(files("outsystems").joinpath(name).read_text(), mimetype="application/json")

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
                return jsonify({"status": "draining"}), HTTPStatus.SERVICE_UNAVAILABLE
            if serving:
                self.publisher.ping()
                self.status.ready = True
            elif not self.status.ready:
                return jsonify({"status": "starting"}), HTTPStatus.SERVICE_UNAVAILABLE
            return jsonify({"status": "ready"}), HTTPStatus.OK

        @app.get("/readyz/read")
        def read_ready() -> tuple[Response, int]:
            """
            Expose SQL-read readiness independently of queued write admission.

            Returns:
                tuple[Response, int]: Read capability readiness.
            """
            if self.status.stop.is_set() or not serving:
                return jsonify({"status": "unavailable"}), HTTPStatus.SERVICE_UNAVAILABLE
            self.store.ping()
            return jsonify({"status": "ready"}), HTTPStatus.OK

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
            return jsonify(self.status.snapshot())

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
                code = error.code or HTTPStatus.INTERNAL_SERVER_ERROR
            elif isinstance(error, InvalidWork):
                code = HTTPStatus.BAD_REQUEST
            elif isinstance(error, ConflictingWork):
                code = HTTPStatus.CONFLICT
            elif isinstance(error, DependencyUnavailable):
                self.status.ready = False
                code = HTTPStatus.SERVICE_UNAVAILABLE
            else:
                code = HTTPStatus.INTERNAL_SERVER_ERROR
            LOGGER.info("HTTP work failed: type=%s status=%s", type(error).__name__, code)
            return jsonify({"error": "work-unavailable" if code >= HTTPStatus.INTERNAL_SERVER_ERROR else "invalid-work"}), code

        @app.after_request
        def completed(response: Response) -> Response:
            """
            Record only bounded status classes after response construction.

            Args:
                response (Response): Owned response.

            Returns:
                Response: The unchanged response.
            """
            timing = request.environ.get(TIMING_KEY)
            if isinstance(timing, RequestTiming):
                total = time.perf_counter() - timing.started
                self.status.traffic.server_time.labels("api", "server", self.status.traffic.stack).observe(total)
                response.headers["Server-Timing"] = ",".join(
                    [
                        f"api;dur={total * 1000:.3f}",
                        *[f"{target};dur={seconds * 1000:.3f}" for target, seconds in sorted(timing.dependencies.items())],
                    ]
                )
                response.headers["X-Outsystems-Controller"] = "static"
            self.status.requests.labels(str(response.status_code // 100) + "xx").inc()
            return response

        return app
