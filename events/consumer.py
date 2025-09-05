"""Event consumer for RabbitMQ with handler registry and graceful stop."""

from __future__ import annotations

import json
import logging
import os
import signal
import sys
from typing import Any, Callable, Dict, Iterable, Optional

import pika


logger = logging.getLogger(__name__)
Handler = Callable[[Dict[str, Any]], None]


class EventConsumer:
    """Consume events from RabbitMQ and dispatch to handlers.

    The consumer expects messages with an envelope:
        {
          "event_id": "...",
          "event_type": "notification.email.created",
          "timestamp": 1700000000,
          "payload": { ... }
        }

    Args:
        broker_url: AMQP URL.
        exchange: Topic exchange name.
        queue: Queue name to consume from.
        binding_keys: Routing keys to bind (e.g. ["notification.#"]).
        prefetch: Prefetch count for QoS.
    """

    def __init__(
        self,
        broker_url: Optional[str] = None,
        *,
        exchange: str = "notifications",
        queue: str = "notifications",
        binding_keys: Optional[Iterable[str]] = None,
        prefetch: int = 10,
    ) -> None:
        self.broker_url = broker_url or os.getenv(
            "EVENT_BROKER_URL", "amqp://guest:guest@rabbitmq:5672/"
        )
        self.exchange = exchange
        self.queue = queue
        self.binding_keys = list(binding_keys) if binding_keys else ["#"]
        self.prefetch = prefetch

        self._connection: Optional[pika.BlockingConnection] = None
        self._channel: Optional[pika.adapters.blocking_connection.BlockingChannel] = None
        self._handlers: Dict[str, Handler] = {}

    def register_handler(self, event_type: str, handler: Handler) -> None:
        """Register a handler for a specific event_type."""
        self._handlers[event_type] = handler

    def _connect(self) -> None:
        params = pika.URLParameters(self.broker_url)
        self._connection = pika.BlockingConnection(params)
        self._channel = self._connection.channel()
        self._channel.exchange_declare(
            exchange=self.exchange, exchange_type="topic", durable=True
        )
        self._channel.queue_declare(queue=self.queue, durable=True)
        for key in self.binding_keys:
            self._channel.queue_bind(
                exchange=self.exchange, queue=self.queue, routing_key=key
            )
        self._channel.basic_qos(prefetch_count=self.prefetch)

    def _on_message(
        self,
        channel: pika.adapters.blocking_connection.BlockingChannel,
        method: pika.spec.Basic.Deliver,
        properties: pika.BasicProperties,
        body: bytes,
    ) -> None:
        try:
            envelope = json.loads(body.decode("utf-8"))
            event_type = str(envelope.get("event_type") or "")
            handler = self._handlers.get(event_type)

            if not handler:
                logger.info("No handler for %s, acking", event_type)
                channel.basic_ack(delivery_tag=method.delivery_tag)

                return

            handler(envelope)  # user code

            channel.basic_ack(delivery_tag=method.delivery_tag)

        except Exception as exc:  # noqa: BLE001
            logger.exception("Error processing message: %s", exc)
            # DLQ strategy can be added later; for now, don't requeue to avoid poison loop.
            channel.basic_nack(delivery_tag=method.delivery_tag, requeue=False)

    def start(self) -> None:
        """Start consuming until interrupted (Ctrl+C or SIGTERM)."""
        self._connect()
        assert self._channel is not None

        self._channel.basic_consume(queue=self.queue, on_message_callback=self._on_message)
        logger.info(
            "Consuming from queue=%s (bindings=%s) on exchange=%s",
            self.queue,
            self.binding_keys,
            self.exchange,
        )

        # Graceful shutdown on signals
        def _stop_signal(signum, frame):  # noqa: ANN001
            logger.info("Received signal %s, stopping consumer...", signum)
            try:
                if self._channel and self._channel.is_open:
                    self._channel.stop_consuming()
            finally:
                if self._connection and self._connection.is_open:
                    self._connection.close()
            sys.exit(0)

        signal.signal(signal.SIGINT, _stop_signal)
        signal.signal(signal.SIGTERM, _stop_signal)

        try:
            self._channel.start_consuming()
        finally:
            if self._connection and self._connection.is_open:
                self._connection.close()

    def is_connected(self) -> bool:
        """Return whether the consumer has an active connection."""

        return bool(self._connection and self._connection.is_open)
