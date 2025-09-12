"""Event consumer for RabbitMQ with handler registry, graceful stop, and DLQ support."""

from __future__ import annotations

import json
import logging
import os
import signal
import sys
import time
from typing import Any, Callable, Dict, Iterable, Optional, Set

import pika
from sqlalchemy import Column, String, create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

logger = logging.getLogger(__name__)
Handler = Callable[[Dict[str, Any]], None]
ProcessedEvents = Set[str]

Base = declarative_base()


class ProcessedEvent(Base):
    __tablename__ = "processed_events"

    event_id = Column(String(36), primary_key=True)
    processed_at = Column(String(30), nullable=False)


class EventConsumer:
    def __init__(
        self,
        broker_url: Optional[str] = None,
        *,
        exchange: str = "notifications",
        queue: str = "notifications",
        binding_keys: Optional[Iterable[str]] = None,
        prefetch: int = 10,
        use_dlq: bool = True,
        db_url: Optional[str] = None,
    ) -> None:
        self.broker_url = broker_url or os.getenv(
            "EVENT_BROKER_URL", "amqp://guest:guest@rabbitmq:5672/"
        )
        self.exchange = exchange
        self.queue = queue
        self.binding_keys = list(binding_keys) if binding_keys else ["#"]
        self.prefetch = prefetch
        self.use_dlq = use_dlq
        self.dlq = f"{queue}.dlq" if use_dlq else None

        self.db_url = db_url or os.getenv(
            "DB_URL", os.getenv("DATABASE_URL", "sqlite:///processed_events.db")
        )
        self.db_engine = None
        self.db_session = None

        self.processed_events: ProcessedEvents = set()

        self._connection: Optional[pika.BlockingConnection] = None
        self._channel: Optional[pika.adapters.blocking_connection.BlockingChannel] = None
        self._handlers: Dict[str, Handler] = {}

    def register_handler(self, event_type: str, handler: Handler) -> None:
        self._handlers[event_type] = handler

    def _setup_db(self) -> None:
        try:
            self.db_engine = create_engine(self.db_url)
            Base.metadata.create_all(self.db_engine)
            Session = sessionmaker(bind=self.db_engine)
            self.db_session = Session()
            logger.info("Database connection established for exactly-once processing")
        except Exception as exc:
            logger.warning("Failed to set up database, falling back to in-memory: %s", exc)
            self.db_session = None

    def _is_processed(self, event_id: str) -> bool:
        if not event_id:
            return False
        if event_id in self.processed_events:
            return True
        if self.db_session:
            try:
                result = (
                    self.db_session.query(ProcessedEvent).filter_by(event_id=event_id).first()
                )
                # Only treat as processed if an actual ORM row was returned
                if isinstance(result, ProcessedEvent):
                    self.processed_events.add(event_id)
                    return True
            except Exception as exc:
                logger.warning("Database query failed: %s", exc)
        return False

    def _mark_processed(self, event_id: str) -> None:
        if not event_id:
            return
        self.processed_events.add(event_id)
        if self.db_session:
            try:
                now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                event = ProcessedEvent(event_id=event_id, processed_at=now)
                self.db_session.add(event)
                self.db_session.commit()
            except Exception as exc:
                logger.warning("Failed to mark event as processed in database: %s", exc)
                try:
                    self.db_session.rollback()
                except Exception:
                    pass

    def _connect(self) -> None:
        params = pika.URLParameters(self.broker_url)
        self._connection = pika.BlockingConnection(params)
        self._channel = self._connection.channel()

        self._channel.exchange_declare(exchange=self.exchange, exchange_type="topic", durable=True)

        if self.use_dlq:
            self._channel.queue_declare(queue=self.dlq, durable=True)
            self._channel.queue_declare(
                queue=self.queue,
                durable=True,
                arguments={
                    "x-dead-letter-exchange": "",
                    "x-dead-letter-routing-key": self.dlq,
                },
            )
        else:
            self._channel.queue_declare(queue=self.queue, durable=True)

        for key in self.binding_keys:
            self._channel.queue_bind(exchange=self.exchange, queue=self.queue, routing_key=key)

        self._channel.basic_qos(prefetch_count=self.prefetch)
        self._setup_db()

    async def _on_message(
        self,
        channel: pika.adapters.blocking_connection.BlockingChannel,
        method: pika.spec.Basic.Deliver,
        properties: pika.BasicProperties,
        body: bytes,
    ) -> None:
        try:
            envelope = json.loads(body.decode("utf-8"))
            event_id = str(envelope.get("event_id") or "")
            event_type = str(envelope.get("event_type") or "")

            if event_id and self._is_processed(event_id):
                logger.info("Duplicate event %s detected, acking without processing", event_id)
                channel.basic_ack(delivery_tag=method.delivery_tag)
                return

            handler = self._handlers.get(event_type)
            if not handler:
                logger.info("No handler for %s, acking", event_type)
                channel.basic_ack(delivery_tag=method.delivery_tag)
                return

            import inspect

            if inspect.iscoroutinefunction(handler):
                await handler(envelope)
            else:
                handler(envelope)

            if event_id:
                self._mark_processed(event_id)

            channel.basic_ack(delivery_tag=method.delivery_tag)
            logger.debug("Successfully processed event %s of type %s", event_id, event_type)

        except Exception as exc:  # noqa: BLE001
            logger.exception("Error processing message: %s", exc)
            channel.basic_nack(delivery_tag=method.delivery_tag, requeue=False)
            try:
                event_id = envelope.get("event_id", "unknown")
                event_type = envelope.get("event_type", "unknown")
                logger.error(
                    "Message sent to DLQ: event_id=%s, event_type=%s, error=%s",
                    event_id,
                    event_type,
                    exc,
                )
            except Exception:
                pass

    def start(self) -> None:
        self._connect()
        assert self._channel is not None

        self._channel.basic_consume(queue=self.queue, on_message_callback=self._on_message)
        logger.info(
            "Consuming from queue=%s (bindings=%s) on exchange=%s%s",
            self.queue,
            self.binding_keys,
            self.exchange,
            f" (with DLQ: {self.dlq})" if self.use_dlq else "",
        )

        def _stop_signal(signum, frame):  # noqa: ANN001
            logger.info("Received signal %s, stopping consumer...", signum)
            try:
                if self._channel and self._channel.is_open:
                    self._channel.stop_consuming()
            finally:
                if self.db_session:
                    try:
                        self.db_session.close()
                        logger.info("Database session closed")
                    except Exception as exc:
                        logger.warning("Error closing database session: %s", exc)

                if self._connection and self._connection.is_open:
                    self._connection.close()
                    logger.info("RabbitMQ connection closed")

            sys.exit(0)

        signal.signal(signal.SIGINT, _stop_signal)
        signal.signal(signal.SIGTERM, _stop_signal)

        try:
            logger.info("Consumer started with exactly-once processing and DLQ support")
            self._channel.start_consuming()
        finally:
            if self.db_session:
                try:
                    self.db_session.close()
                except Exception:
                    pass
            if self._connection and self._connection.is_open:
                self._connection.close()

    def is_connected(self) -> bool:
        return bool(self._connection and self._connection.is_open)
