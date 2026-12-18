"""
Publish acknowledged order work and bounded invalid-envelope diagnostics with the official Kafka SDK.
"""

from __future__ import annotations

import json
import time
from threading import Event
from typing import TYPE_CHECKING

from attrs import define, field
from confluent_kafka import KafkaError, KafkaException, Message, Producer

from outsystems.exceptions import DependencyUnavailable

if TYPE_CHECKING:
    from outsystems.configuration import Settings
    from outsystems.models import Order


@define
class KafkaPublisher:
    """
    Own an idempotent producer; uncertain HTTP delivery retains the caller's stable UUID.

    Attributes:
        settings (Settings): Central broker, topic and TLS configuration.
    """

    settings: Settings
    _producer: Producer = field(init=False, repr=False)

    def __attrs_post_init__(self) -> None:
        """
        Configure all-replica acknowledgement and bounded producer admission.

        Returns:
            None: The producer is ready for lazy connection establishment.
        """
        settings = self.settings
        self._producer = Producer(
            {**settings.kafka(), "acks": "all", "enable.idempotence": True, "message.timeout.ms": 5000, "queue.buffering.max.messages": 128}
        )

    def send(self, topic: str, key: str, value: dict[str, str | int]) -> None:
        """
        Wait for this message's actual broker delivery result.

        Args:
            topic (str): Configured destination topic.
            key (str): Stable work or diagnostic identity.
            value (dict[str, str | int]): Bounded validated envelope.

        Returns:
            None: The broker acknowledged this record.

        Raises:
            DependencyUnavailable: Queue admission, broker delivery or its deadline failed.
        """
        delivered = Event()
        failures: list[KafkaError] = []

        def acknowledge(error: KafkaError | None, message: Message) -> None:
            """
            Capture the selected record's delivery result.

            Args:
                error (KafkaError | None): Broker failure, otherwise success.
                message (Message): SDK-owned record metadata.

            Returns:
                None: Completion state is published to the waiting caller.
            """
            del message
            if error is not None:
                failures.append(error)
            delivered.set()

        try:
            self._producer.produce(topic, key=key.encode(), value=json.dumps(value).encode(), on_delivery=acknowledge)
            deadline = time.monotonic() + 6
            while not delivered.is_set() and time.monotonic() < deadline:
                self._producer.poll(0.05)
            if not delivered.is_set() or failures:
                raise DependencyUnavailable("Kafka delivery remains unacknowledged")
        except (BufferError, KafkaException) as error:
            raise DependencyUnavailable("Kafka delivery failed") from error

    def publish(self, order: Order) -> None:
        """
        Keep all retries of one UUID on the same Kafka partition.

        Args:
            order (Order): Validated order envelope.

        Returns:
            None: Kafka acknowledged admission.
        """
        self.send(self.settings.topic, str(order.request_id), dict(order.wire()))

    def ping(self) -> None:
        """
        Require topic metadata through the configured transport.

        Returns:
            None: The topic is reachable.

        Raises:
            DependencyUnavailable: The topic or broker is unavailable.
        """
        try:
            metadata = self._producer.list_topics(self.settings.topic, timeout=2)
            if self.settings.topic not in metadata.topics or metadata.topics[self.settings.topic].error is not None:
                raise DependencyUnavailable("The order topic is unavailable")
        except KafkaException as error:
            raise DependencyUnavailable("Kafka metadata is unavailable") from error

    def close(self) -> None:
        """
        Bound final delivery draining during shutdown.

        Returns:
            None: The producer's drain deadline has elapsed.
        """
        self._producer.flush(6)
