# tests/unit/test_consumer.py
"""
Unit tests for events.consumer.EventConsumer.

These tests stub out pika's BlockingConnection/Channel and OS signals so we can
verify connection setup, message dispatch, ack/nack behavior, and graceful
shutdown logic without a real RabbitMQ broker.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any, Callable, Dict, Optional

import pytest

import events.consumer as consumer_mod
from events.consumer import EventConsumer


# -----------------------------
# Dummy pika connection/channel
# -----------------------------
class DummyChannel:
    """A minimal stand-in for pika's BlockingChannel that records calls."""

    def __init__(self) -> None:
        """Initialize an in-memory channel surrogate with call recording."""
        self.is_open = True
        self.declared_exchanges: list[tuple] = []
        self.declared_queues: list[tuple] = []
        self.bindings: list[tuple] = []
        self.prefetch_count: Optional[int] = None
        self.basic_consume_args: Optional[Dict[str, Any]] = None
        self.acked: list[int] = []
        self.nacked: list[tuple[int, bool]] = []
        self.stop_consuming_called = False
        self.start_consuming_called = False
        # Behavior: a callable to invoke when start_consuming is called
        self._start_behavior: Optional[Callable[[], None]] = None

    def exchange_declare(
        self, *, exchange: str, exchange_type: str, durable: bool
    ) -> None:
        """Record exchange declaration."""
        self.declared_exchanges.append((exchange, exchange_type, durable))

    def queue_declare(self, *, queue: str, durable: bool) -> None:
        """Record queue declaration."""
        self.declared_queues.append((queue, durable))

    def queue_bind(self, *, exchange: str, queue: str, routing_key: str) -> None:
        """Record queue binding."""
        self.bindings.append((exchange, queue, routing_key))

    def basic_qos(self, *, prefetch_count: int) -> None:
        """Record QoS prefetch count."""
        self.prefetch_count = prefetch_count

    def basic_consume(self, *, queue: str, on_message_callback: Callable) -> None:
        """Record basic_consume registration."""
        self.basic_consume_args = {
            "queue": queue,
            "on_message_callback": on_message_callback,
        }

    def start_consuming(self) -> None:
        """Invoke test-provided behavior or stop the loop immediately."""
        self.start_consuming_called = True
        if self._start_behavior:
            self._start_behavior()
        else:
            # If not set, simulate an immediate stop by raising a sentinel exception
            raise RuntimeError("Stop test consume loop")

    def stop_consuming(self) -> None:
        """Flag that stop was requested (used by graceful shutdown test)."""
        self.stop_consuming_called = True

    def basic_ack(self, *, delivery_tag: int) -> None:
        """Record an ack for a given delivery tag."""
        self.acked.append(delivery_tag)

    def basic_nack(self, *, delivery_tag: int, requeue: bool) -> None:
        """Record a nack for a given delivery tag and requeue flag."""
        self.nacked.append((delivery_tag, requeue))

    def set_start_behavior(self, func: Callable[[], None]) -> None:
        """Provide a function run when start_consuming is invoked.

        Args:
            func: Callable that will be executed when consuming starts.
        """
        self._start_behavior = func


class DummyConnection:
    """A minimal stand-in for pika.BlockingConnection that hands out a DummyChannel."""

    def __init__(self, *_args, **_kwargs) -> None:
        """Initialize a connection with a single DummyChannel."""
        self._channel = DummyChannel()
        self.is_open = True

    def channel(self) -> DummyChannel:
        """Return the underlying dummy channel.

        Returns:
            DummyChannel: The dummy channel instance.
        """

        return self._channel

    def close(self) -> None:
        """Close the dummy connection."""
        self.is_open = False


class TestStop(Exception):
    """Sentinel exception used to break out of start_consuming in tests.

    Prevent pytest from collecting it as a test class by setting __test__ to False.
    """

    __test__ = False


# -----------------------------
# Fixtures
# -----------------------------
@pytest.fixture
def patch_pika(monkeypatch):
    """Patch pika.BlockingConnection and URLParameters to use dummies.

    Args:
        monkeypatch: Pytest monkeypatch fixture.

    Returns:
        Any: The patched pika module (as seen by consumer_mod).
    """
    monkeypatch.setattr(consumer_mod.pika, "BlockingConnection", DummyConnection)

    class _NoOpURLParams:
        def __init__(self, url: str) -> None:
            self.url = url

    monkeypatch.setattr(consumer_mod.pika, "URLParameters", _NoOpURLParams)

    return consumer_mod.pika


@pytest.fixture
def patched_signals(monkeypatch):
    """Capture signal.signal registrations during EventConsumer.start().

    Args:
        monkeypatch: Pytest monkeypatch fixture.

    Returns:
        list[tuple[int, Callable]]: A list of (signal_number, handler) pairs.
    """
    calls: list[tuple[int, Callable]] = []

    def _fake_signal(sig_num, handler):
        calls.append((sig_num, handler))
        # Return a dummy previous handler
        return lambda *_a, **_k: None

    monkeypatch.setattr(consumer_mod.signal, "signal", _fake_signal)

    return calls


# -----------------------------
# Tests: message dispatch paths
# -----------------------------
def _make_delivery(delivery_tag: int = 1):
    """Create a dummy `method` object containing a delivery_tag, to mimic pika.

    Args:
        delivery_tag: The delivery tag to embed in the dummy method.

    Returns:
        SimpleNamespace: Object with a delivery_tag attribute.
    """

    return SimpleNamespace(delivery_tag=delivery_tag)


def test_on_message_ack_when_no_handler():
    """Ack unknown event types (no registered handler) and do not requeue."""
    c = EventConsumer()
    ch = DummyChannel()

    envelope = {"event_id": "e1", "event_type": "unknown.event", "payload": {"x": 1}}
    body = json.dumps(envelope).encode("utf-8")

    c._on_message(ch, _make_delivery(11), SimpleNamespace(), body)

    assert ch.acked == [11]
    assert ch.nacked == []


def test_on_message_dispatches_to_handler_and_acks():
    """Dispatch to a registered handler and ack when it completes successfully."""
    c = EventConsumer()
    ch = DummyChannel()

    received: list[Dict[str, Any]] = []

    def handler(envelope: Dict[str, Any]) -> None:
        received.append(envelope)

    c.register_handler("notification.email.created", handler)

    envelope = {
        "event_id": "e2",
        "event_type": "notification.email.created",
        "payload": {"user_id": 42},
    }
    body = json.dumps(envelope).encode("utf-8")

    c._on_message(ch, _make_delivery(22), SimpleNamespace(), body)

    assert received == [envelope]
    assert ch.acked == [22]
    assert ch.nacked == []


def test_on_message_handler_raises_results_in_nack_no_requeue():
    """Nack without requeue when the handler raises (avoid poison loops)."""
    c = EventConsumer()
    ch = DummyChannel()

    def handler(_envelope: Dict[str, Any]) -> None:
        raise ValueError("boom")

    c.register_handler("notification.sms.created", handler)

    envelope = {
        "event_id": "e3",
        "event_type": "notification.sms.created",
        "payload": {"user_id": 99},
    }
    body = json.dumps(envelope).encode("utf-8")

    c._on_message(ch, _make_delivery(33), SimpleNamespace(), body)

    assert ch.acked == []
    assert ch.nacked == [(33, False)]


def test_on_message_malformed_json_results_in_nack():
    """Nack (requeue=False) when the body cannot be parsed as JSON."""
    c = EventConsumer()
    ch = DummyChannel()

    bad_body = b"{not-json"

    c._on_message(ch, _make_delivery(44), SimpleNamespace(), bad_body)

    assert ch.acked == []
    assert ch.nacked == [(44, False)]


# -----------------------------
# Tests: connection setup / QoS / bindings
# -----------------------------
def test_connect_declares_exchange_queue_binds_and_sets_qos(
    monkeypatch, patch_pika
):
    """Declare exchange+queue, bind routing keys, and set QoS prefetch."""
    c = EventConsumer(
        broker_url="amqp://guest:guest@localhost:5672/",
        exchange="ex-notify",
        queue="q-notify",
        binding_keys=("notification.#", "audit.#"),
        prefetch=7,
    )

    c._connect()

    # Verify connection and channel are established
    assert isinstance(c._connection, DummyConnection)
    assert isinstance(c._channel, DummyChannel)
    assert c.is_connected() is True

    ch: DummyChannel = c._channel  # type: ignore[assignment]
    # Exchange declared (topic/durable)
    assert ("ex-notify", "topic", True) in ch.declared_exchanges
    # Queue declared (durable)
    assert ("q-notify", True) in ch.declared_queues
    # Bindings created for each key
    assert ("ex-notify", "q-notify", "notification.#") in ch.bindings
    assert ("ex-notify", "q-notify", "audit.#") in ch.bindings
    # QoS prefetch set
    assert ch.prefetch_count == 7

    # After closing the connection, is_connected() should report False
    c._connection.close()  # type: ignore[union-attr]
    assert c.is_connected() is False


# -----------------------------
# Tests: start() consumption loop & graceful close
# -----------------------------
def test_start_registers_signal_handlers_and_starts_consuming_then_closes(
    monkeypatch, patch_pika, patched_signals
):
    """Ensure start() wires consume callback, registers signals, and closes connection.

    Expectations:
      - basic_consume is called with a callable callback
      - SIGINT and SIGTERM handlers are registered
      - start_consuming is invoked
      - connection is closed in the finally block even when the loop exits via exception
    """
    # Wrap the real _connect so we can inject the behavior on the *new* channel
    real_connect = consumer_mod.EventConsumer._connect

    def patched_connect(self):  # type: ignore[no-redef]
        real_connect(self)
        ch = self._channel
        assert isinstance(ch, DummyChannel)
        ch.set_start_behavior(lambda: (_ for _ in ()).throw(TestStop("stop now")))

    monkeypatch.setattr(consumer_mod.EventConsumer, "_connect", patched_connect)

    c = EventConsumer(
        exchange="ex", queue="q", binding_keys=("notification.#",), prefetch=3
    )

    with pytest.raises(TestStop):
        c.start()

    # Connection is closed in finally
    assert c._connection is not None
    assert c._connection.is_open is False  # type: ignore[union-attr]

    ch: DummyChannel = c._channel  # type: ignore[assignment]
    assert ch.start_consuming_called is True

    # Ensure basic_consume was set up with our queue and a callable callback
    assert ch.basic_consume_args is not None
    assert ch.basic_consume_args["queue"] == "q"
    assert callable(ch.basic_consume_args["on_message_callback"])

    # Two signal handlers should have been registered (SIGINT and SIGTERM)
    registered = {sig for sig, _handler in patched_signals}
    assert consumer_mod.signal.SIGINT in registered
    assert consumer_mod.signal.SIGTERM in registered
