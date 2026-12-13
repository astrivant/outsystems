"""
Apply queued work with durable SQL receipts before committing Kafka offsets.
"""

from __future__ import annotations

import json
import logging
import time
from typing import TYPE_CHECKING

from attrs import frozen
from confluent_kafka import Consumer, KafkaException, Message

from outsystems.exceptions import ConflictingWork, DependencyUnavailable, InvalidWork
from outsystems.models import Order, StockAdjustment, parse_adjustment, parse_order

if TYPE_CHECKING:
    from outsystems.configuration import Settings
    from outsystems.contracts import CatalogCache, Store
    from outsystems.kafka import KafkaPublisher
    from outsystems.service import Status

LOGGER = logging.getLogger(__name__)


def parse_record(body: object, key: object) -> Order:
    """
    Validate bounded Kafka bytes and the stable partition key.

    Args:
        body (object): SDK-owned value bytes.
        key (object): SDK-owned identity bytes.

    Returns:
        Order: Validated work with matching routing identity.

    Raises:
        InvalidWork: The encoding, size, envelope or key is invalid.
    """
    if not isinstance(body, bytes) or len(body) > 8192:
        raise InvalidWork("The envelope size or encoding is invalid")
    try:
        order: Order
        value = json.loads(body.decode("utf-8"))
        if isinstance(value, dict) and value.get("operation") == "adjust-stock":
            order = parse_adjustment({name: field for name, field in value.items() if name != "operation"})
        else:
            order = parse_order(value)
    except (json.JSONDecodeError, UnicodeDecodeError, RecursionError) as error:
        raise InvalidWork("The work encoding is invalid") from error
    if key != str(order.request_id).encode():
        raise InvalidWork("The work key differs from its identity")
    return order


def poll(consumer: Consumer) -> Message | None:
    """
    Translate a bounded SDK poll into a checked message or idle state.

    Args:
        consumer (Consumer): Owned Kafka consumer.

    Returns:
        Message | None: A valid record or idle state.

    Raises:
        KafkaException: The SDK reports a polling error.
    """
    message = consumer.poll(0.5)
    if message is not None:
        error = message.error()
        if error is not None:
            raise KafkaException(error)
    return message


@frozen
class Collector:
    """
    Own one serial partition-consumer loop per process and cooperative shutdown.

    Attributes:
        settings (Settings): Central Kafka group and topic configuration.
        store (Store): Authoritative SQL writer.
        publisher (KafkaPublisher): Acknowledged diagnostics publisher.
        cache (CatalogCache): Post-commit invalidation boundary.
        status (Status): Owned stop event and metrics.
    """

    settings: Settings
    store: Store
    publisher: KafkaPublisher
    cache: CatalogCache
    status: Status

    def run(self) -> None:
        """
        Poll, apply, invalidate and acknowledge work in that order.

        Invalid envelopes produce payload-free source coordinates before acknowledgement.
        SQL failures use six bounded attempts; shutdown preserves an uncommitted offset.

        Returns:
            None: Shutdown or a bounded fatal dependency failure closed the consumer.
        """
        consumer = Consumer(
            {
                **self.settings.kafka(),
                "group.id": self.settings.group,
                "enable.auto.commit": False,
                "enable.auto.offset.store": False,
                "auto.offset.reset": "earliest",
                "max.poll.interval.ms": 120000,
            }
        )
        try:
            self.publisher.ping()
            self.store.ping()
            consumer.subscribe([self.settings.topic])
            self.status.ready = True
            LOGGER.info("Kafka collector started")
            while not self.status.stop.is_set():
                started = time.perf_counter()
                message = poll(consumer)
                if message is None:
                    continue
                self.status.traffic.record("collector", "consumer-poll", time.perf_counter() - started, False, source="kafka")
                try:
                    order = parse_record(message.value(), message.key())
                except InvalidWork:
                    partition = message.partition()
                    offset = message.offset()
                    self.publisher.send(
                        self.settings.dead_letter_topic,
                        f"{message.partition()}:{message.offset()}",
                        {
                            "topic": self.settings.topic,
                            "partition": partition if partition is not None else -1,
                            "offset": offset if offset is not None else -1,
                            "reason": "invalid-envelope",
                        },
                    )
                    consumer.commit(message=message, asynchronous=False)
                    self.status.outcomes.labels("invalid").inc()
                    continue
                for attempt in range(6):
                    try:
                        with (
                            self.status.work.track_inprogress(),
                            self.status.dependencies.labels("sql").time(),
                            self.status.traffic.scope("sql-write", "apply"),
                        ):
                            result = self.store.adjust(order) if isinstance(order, StockAdjustment) else self.store.apply(order)
                        self.status.ready = True
                        self.cache.invalidate()
                        consumer.commit(message=message, asynchronous=False)
                        self.status.outcomes.labels("accepted" if result.accepted else "rejected").inc()
                        break
                    except ConflictingWork:
                        consumer.commit(message=message, asynchronous=False)
                        self.status.outcomes.labels("conflict").inc()
                        break
                    except DependencyUnavailable:
                        self.status.ready = False
                        LOGGER.info("SQL outcome pending: attempt=%s", attempt + 1)
                        if attempt == 5:
                            self.status.failed = True
                            self.status.stop.set()
                            return
                        if self.status.stop.wait(min(8, 2**attempt)):
                            return
                    self.status.ready = True
        except DependencyUnavailable, KafkaException:
            LOGGER.error("Collector dependency failed; preserving uncommitted work")
            self.status.failed = True
            self.status.stop.set()
        finally:
            self.status.ready = False
            consumer.close()
            LOGGER.info("Kafka collector closed")
